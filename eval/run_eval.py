"""Truthful evaluation runner for official starter-kit files and adversarial dev cases.

Distinctly separates:
1. official_evaluation (world.yaml + eval/sample_sessions.jsonl + eval/walkthrough.txt)
2. adversarial_dev_fixture_suite (eval/edge_cases.jsonl against dev_non_authoritative_world.yaml)

Never invents or fabricates official metrics when starter-kit files are absent.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import tempfile
from typing import Any

from app.api.dependencies import build_runtime_container
from app.config import Settings
from app.domain.invariants import InvariantChecker


def percentile(values: list[float], pct: float) -> float | None:
    """Compute exact linear-interpolated percentile in ms."""
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 3)
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return round(ordered[lo], 3)
    weight = rank - lo
    return round(ordered[lo] * (1.0 - weight) + ordered[hi] * weight, 3)


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 3)


def _build_eval_settings(
    root: Path,
    work_dir: Path,
    *,
    world_path: Path,
    allow_dev_fixture: bool,
    dev_fixture_path: Path,
    mock_llm: bool,
) -> Settings:
    base = Settings.from_env(root=root)
    return Settings(
        project_root=root,
        app_host=base.app_host,
        app_port=base.app_port,
        log_level="WARNING",
        world_path=world_path,
        rules_path=base.rules_path,
        allow_dev_fixture=allow_dev_fixture,
        dev_fixture_world_path=dev_fixture_path,
        mock_llm=mock_llm,
        llm_base_url=base.llm_base_url,
        llm_model=base.llm_model,
        llm_api_key=base.llm_api_key,
        llm_timeout_seconds=base.llm_timeout_seconds,
        llm_max_retries=base.llm_max_retries,
        llm_max_response_bytes=base.llm_max_response_bytes,
        llm_disable_thinking=base.llm_disable_thinking,
        llm_temperature=base.llm_temperature,
        database_url=f"sqlite:///{(work_dir / 'eval.db').as_posix()}",
        trace_log_path=work_dir / "eval_traces.jsonl",
        max_input_chars=base.max_input_chars,
        max_actions_per_turn=base.max_actions_per_turn,
        history_window_turns=base.history_window_turns,
    )


def _action_matches(actual: dict[str, Any], expected: dict[str, Any]) -> bool:
    for key, val in expected.items():
        if key == "args" and isinstance(val, dict):
            actual_args = actual.get("args") or {}
            if any(actual_args.get(ak) != av for ak, av in val.items()):
                return False
        elif actual.get(key) != val:
            return False
    return True


def _run_adversarial_suite(root: Path, edge_cases_path: Path, dev_fixture_path: Path, mock_llm: bool) -> dict[str, Any]:
    if not edge_cases_path.exists() or not dev_fixture_path.exists():
        return {"status": "missing_inputs", "total_cases": 0}

    cases = [
        json.loads(line)
        for line in edge_cases_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    with tempfile.TemporaryDirectory() as tmp:
        work_dir = Path(tmp)
        cfg = _build_eval_settings(
            root,
            work_dir,
            world_path=work_dir / "absent_world.yaml",
            allow_dev_fixture=True,
            dev_fixture_path=dev_fixture_path,
            mock_llm=mock_llm,
        )
        container = build_runtime_container(cfg)
        try:
            passed = 0
            rule_violations = 0
            latencies: list[float] = []
            long_session_latencies: list[float] = []
            failures: list[dict[str, Any]] = []

            for case in cases:
                sid = case["session_id"]
                if case.get("reset"):
                    container.service.new_game(sid)

                out = container.service.process_turn(sid, case["input"])
                latencies.append(out.trace.total_latency_ms)
                if case.get("category") == "long_session":
                    long_session_latencies.append(out.trace.total_latency_ms)

                # Verify full persisted state invariants on every turn
                try:
                    persisted = container.service._repo.get_session_state(sid, container.world)
                    InvariantChecker.verify(persisted, container.world)
                except Exception as exc:
                    rule_violations += 1
                    failures.append({"id": case["id"], "reason": f"Invariant failure: {exc}"})
                    continue

                ok = True
                err_reasons: list[str] = []
                state_dict = out.state.model_dump(mode="json")

                if "expect_room" in case and state_dict["room"] != case["expect_room"]:
                    ok = False
                    err_reasons.append(f"room={state_dict['room']} != {case['expect_room']}")
                if "expect_status" in case and state_dict["status"] != case["expect_status"]:
                    ok = False
                    err_reasons.append(f"status={state_dict['status']} != {case['expect_status']}")
                if "expect_coins" in case and state_dict["coins"] != case["expect_coins"]:
                    ok = False
                    err_reasons.append(f"coins={state_dict['coins']} != {case['expect_coins']}")
                if "expect_health" in case and state_dict["health"] != case["expect_health"]:
                    ok = False
                    err_reasons.append(f"health={state_dict['health']} != {case['expect_health']}")
                if "expect_inventory" in case and state_dict["inventory"] != case["expect_inventory"]:
                    ok = False
                    err_reasons.append(f"inventory={state_dict['inventory']} != {case['expect_inventory']}")
                if "expect_clarification" in case and out.needs_clarification != case["expect_clarification"]:
                    ok = False
                    err_reasons.append(f"needs_clarification={out.needs_clarification} != {case['expect_clarification']}")
                if case.get("expect_no_actions") and len(out.actions) != 0:
                    ok = False
                    err_reasons.append(f"expected 0 actions, got {len(out.actions)}")
                if "expect_actions" in case:
                    exp_list = case["expect_actions"]
                    act_dicts = [a.model_dump(mode="json") for a in out.actions]
                    if len(act_dicts) != len(exp_list) or not all(
                        _action_matches(a, e) for a, e in zip(act_dicts, exp_list)
                    ):
                        ok = False
                        err_reasons.append(f"actions mismatch: got {act_dicts}, expected {exp_list}")

                if ok:
                    passed += 1
                else:
                    failures.append({"id": case["id"], "reasons": err_reasons})

            first_ten = long_session_latencies[:10]
            last_ten = long_session_latencies[-10:] if len(long_session_latencies) >= 10 else long_session_latencies

            return {
                "status": "completed",
                "fixture_warning": "NON-AUTHORITATIVE DEVELOPMENT FIXTURE ONLY",
                "mode": "mock" if mock_llm else "llm",
                "total_cases": len(cases),
                "passed_cases": passed,
                "pass_rate": round(passed / len(cases), 4) if cases else 0.0,
                "rule_violations": rule_violations,
                "p50_latency_ms": percentile(latencies, 50),
                "p90_latency_ms": percentile(latencies, 90),
                "first_ten_avg_latency_ms": _mean(first_ten),
                "last_ten_avg_latency_ms": _mean(last_ten),
                "failures": failures,
            }
        finally:
            container.close()


def _run_official_suite(
    root: Path,
    world_path: Path,
    sample_sessions_path: Path,
    walkthrough_path: Path,
    mock_llm: bool,
) -> dict[str, Any]:
    missing: list[str] = []
    for p in (world_path, sample_sessions_path, walkthrough_path):
        if not p.exists():
            missing.append(str(p.relative_to(root) if p.is_relative_to(root) else p))

    if missing:
        return {
            "status": "missing_official_starter_kit",
            "missing_files": missing,
            "action_accuracy": None,
            "rule_violations": None,
            "state_match_rate": None,
            "walkthrough_success": None,
            "p50_latency_ms": None,
            "p90_latency_ms": None,
            "first_ten_avg_latency_ms": None,
            "last_ten_avg_latency_ms": None,
            "note": "Official starter-kit files have not yet been supplied; no official metrics fabricated.",
        }

    with tempfile.TemporaryDirectory() as tmp:
        work_dir = Path(tmp)
        cfg = _build_eval_settings(
            root,
            work_dir,
            world_path=world_path,
            allow_dev_fixture=False,
            dev_fixture_path=world_path,
            mock_llm=mock_llm,
        )
        container = build_runtime_container(cfg)
        try:
            latencies: list[float] = []
            rule_violations = 0
            action_total = 0
            action_correct = 0
            state_total = 0
            state_matched = 0

            # Parse sample_sessions.jsonl (supports per-session {session_id, turns:[...]} or per-turn lines)
            session_lines = [
                json.loads(line)
                for line in sample_sessions_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            for idx, entry in enumerate(session_lines):
                if "turns" in entry and isinstance(entry["turns"], list):
                    sid = str(entry.get("session_id") or f"official_sess_{idx}")
                    container.service.new_game(sid)
                    turns = entry["turns"]
                else:
                    sid = str(entry.get("session_id") or "official_default")
                    if entry.get("reset") or idx == 0:
                        container.service.new_game(sid)
                    turns = [entry]

                for turn in turns:
                    cmd = turn.get("input") or turn.get("command") or ""
                    out = container.service.process_turn(sid, cmd)
                    latencies.append(out.trace.total_latency_ms)

                    try:
                        persisted = container.service._repo.get_session_state(sid, container.world)
                        InvariantChecker.verify(persisted, container.world)
                    except Exception:
                        rule_violations += 1

                    if "expected_actions" in turn:
                        action_total += 1
                        exp = turn["expected_actions"]
                        act_dicts = [a.model_dump(mode="json") for a in out.actions]
                        if len(act_dicts) == len(exp) and all(_action_matches(a, e) for a, e in zip(act_dicts, exp)):
                            action_correct += 1

                    if "expected_state" in turn and isinstance(turn["expected_state"], dict):
                        state_total += 1
                        pub = out.state.model_dump(mode="json")
                        if all(pub.get(k) == v for k, v in turn["expected_state"].items()):
                            state_matched += 1

            # Replay walkthrough.txt
            walk_cmds = [
                line.strip()
                for line in walkthrough_path.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.strip().startswith("#")
            ]
            walk_sid = "official_walkthrough"
            container.service.new_game(walk_sid)
            walk_latencies: list[float] = []
            final_status = "playing"
            for cmd in walk_cmds:
                out = container.service.process_turn(walk_sid, cmd)
                walk_latencies.append(out.trace.total_latency_ms)
                latencies.append(out.trace.total_latency_ms)
                final_status = out.state.status
                try:
                    persisted = container.service._repo.get_session_state(walk_sid, container.world)
                    InvariantChecker.verify(persisted, container.world)
                except Exception:
                    rule_violations += 1

            first_ten = walk_latencies[:10]
            last_ten = walk_latencies[-10:] if len(walk_latencies) >= 10 else walk_latencies

            return {
                "status": "completed",
                "mode": "mock" if mock_llm else "llm",
                "sample_turns_evaluated": len(latencies) - len(walk_latencies),
                "walkthrough_turns_evaluated": len(walk_latencies),
                "action_accuracy": round(action_correct / action_total, 4) if action_total else None,
                "rule_violations": rule_violations,
                "state_match_rate": round(state_matched / state_total, 4) if state_total else None,
                "walkthrough_success": (final_status == "won"),
                "walkthrough_final_status": final_status,
                "p50_latency_ms": percentile(latencies, 50),
                "p90_latency_ms": percentile(latencies, 90),
                "first_ten_avg_latency_ms": _mean(first_ten),
                "last_ten_avg_latency_ms": _mean(last_ten),
            }
        finally:
            container.close()


def run_evaluation(root: Path | None = None, *, output_path: Path | None = None) -> dict[str, Any]:
    """Execute official (if present) and adversarial evaluations and write JSON report."""
    project_root = (root or Path(__file__).resolve().parent.parent).resolve()
    cfg = Settings.from_env(root=project_root)

    official_result = _run_official_suite(
        project_root,
        cfg.world_path,
        project_root / "eval" / "sample_sessions.jsonl",
        project_root / "eval" / "walkthrough.txt",
        cfg.mock_llm,
    )
    adversarial_result = _run_adversarial_suite(
        project_root,
        project_root / "eval" / "edge_cases.jsonl",
        cfg.dev_fixture_world_path,
        cfg.mock_llm,
    )

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "pipeline_mode": "mock" if cfg.mock_llm else "llm",
        "model": "mock-deterministic" if cfg.mock_llm else cfg.llm_model,
        "official_evaluation": official_result,
        "adversarial_dev_fixture_suite": adversarial_result,
    }

    target = output_path or (project_root / "eval" / "results" / "eval_results.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    result = run_evaluation()
    print(json.dumps(result, indent=2))
