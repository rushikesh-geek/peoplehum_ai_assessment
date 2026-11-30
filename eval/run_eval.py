"""HTTP API Evaluation Runner for LANTERN.

Replays:
1. candidate_authored_evaluation: eval/sample_sessions.jsonl + eval/walkthrough.txt over HTTP
2. adversarial_evaluation: eval/edge_cases.jsonl + HTTP failure-mode checks (malformed LLM, timeout, 400/404)
3. official_starter_kit_evaluation: clearly reported as unavailable (not supplied)

Exits nonzero when critical checks fail.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
import tempfile
import time
from typing import Any

from fastapi.testclient import TestClient
import httpx

from app.config import Settings
from app.domain.invariants import InvariantChecker
from app.main import create_app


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
        allow_dev_fixture=False,
        dev_fixture_world_path=base.dev_fixture_world_path,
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


def _verify_invariants_via_app(app, session_id: str) -> None:
    container = app.state.container
    persisted = container.service._repo.get_session_state(session_id, container.world)
    InvariantChecker.verify(persisted, container.world)


def _http_post_turn(client: Any, session_id: str, player_input: str) -> tuple[int, dict[str, Any], float]:
    t0 = time.perf_counter()
    resp = client.post("/api/turn", json={"session_id": session_id, "input": player_input})
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    return resp.status_code, resp.json(), elapsed_ms


def _run_candidate_authored_suite(
    client: Any,
    app: Any | None,
    sample_sessions_path: Path,
    walkthrough_path: Path,
    *,
    mode_label: str,
    model_label: str,
) -> dict[str, Any]:
    if not sample_sessions_path.exists() or not walkthrough_path.exists():
        return {"status": "missing_inputs"}

    all_latencies: list[float] = []
    session_latencies: list[float] = []
    rule_violations = 0
    action_total = 0
    action_correct = 0
    state_total = 0
    state_matched = 0
    failures: list[dict[str, Any]] = []

    session_lines = [
        json.loads(line)
        for line in sample_sessions_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    for idx, entry in enumerate(session_lines):
        sid = str(entry.get("session_id") or f"cand_sess_{idx}")
        new_resp = client.post("/api/new", json={"session_id": sid})
        if new_resp.status_code != 200:
            failures.append({"session_id": sid, "reason": f"/api/new returned {new_resp.status_code}"})
            continue

        turns = entry.get("turns", [])
        for t_idx, turn in enumerate(turns, start=1):
            cmd = turn["input"]
            status_code, body, lat_ms = _http_post_turn(client, sid, cmd)
            all_latencies.append(lat_ms)
            session_latencies.append(lat_ms)

            if status_code != 200:
                failures.append({"session_id": sid, "turn": t_idx, "input": cmd, "status": status_code})
                continue

            if app is not None:
                try:
                    _verify_invariants_via_app(app, sid)
                except Exception as exc:
                    rule_violations += 1
                    failures.append({"session_id": sid, "turn": t_idx, "reason": f"Invariant violation: {exc}"})

            if "expected_actions" in turn:
                action_total += 1
                exp = turn["expected_actions"]
                act_dicts = body.get("actions", [])
                if len(act_dicts) == len(exp) and all(_action_matches(a, e) for a, e in zip(act_dicts, exp)):
                    action_correct += 1
                else:
                    failures.append(
                        {
                            "session_id": sid,
                            "turn": t_idx,
                            "type": "action_mismatch",
                            "input": cmd,
                            "expected": exp,
                            "actual": act_dicts,
                        }
                    )

            if "expected_state" in turn:
                state_total += 1
                actual_state = body.get("state", {})
                mismatches = {
                    k: {"expected": v, "actual": actual_state.get(k)}
                    for k, v in turn["expected_state"].items()
                    if actual_state.get(k) != v
                }
                if not mismatches:
                    state_matched += 1
                else:
                    failures.append(
                        {
                            "session_id": sid,
                            "turn": t_idx,
                            "type": "state_mismatch",
                            "input": cmd,
                            "mismatches": mismatches,
                        }
                    )

    # Replay walkthrough.txt over HTTP API
    walk_cmds = [
        line.strip()
        for line in walkthrough_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    walk_sid = "candidate_walkthrough"
    client.post("/api/new", json={"session_id": walk_sid})
    walk_latencies: list[float] = []
    final_status = "playing"
    for w_idx, cmd in enumerate(walk_cmds, start=1):
        status_code, body, lat_ms = _http_post_turn(client, walk_sid, cmd)
        all_latencies.append(lat_ms)
        walk_latencies.append(lat_ms)
        if status_code != 200:
            failures.append({"session_id": walk_sid, "turn": w_idx, "input": cmd, "status": status_code})
            continue
        final_status = body["state"]["status"]
        if app is not None:
            try:
                _verify_invariants_via_app(app, walk_sid)
            except Exception as exc:
                rule_violations += 1
                failures.append({"session_id": walk_sid, "turn": w_idx, "reason": f"Invariant violation: {exc}"})

    first_ten = walk_latencies[:10]
    last_ten = walk_latencies[-10:] if len(walk_latencies) >= 10 else walk_latencies

    return {
        "status": "completed",
        "origin": "candidate_authored_fallback (official starter kit not supplied)",
        "mode": mode_label,
        "model": model_label,
        "sessions_count": len(session_lines),
        "sample_turns_evaluated": len(session_latencies),
        "walkthrough_turns_evaluated": len(walk_latencies),
        "action_accuracy": round(action_correct / action_total, 4) if action_total else 0.0,
        "actions_matched": action_correct,
        "actions_total": action_total,
        "rule_violations": rule_violations,
        "state_match_rate": round(state_matched / state_total, 4) if state_total else 0.0,
        "states_matched": state_matched,
        "states_total": state_total,
        "walkthrough_success": (final_status == "won"),
        "walkthrough_final_status": final_status,
        "p50_latency_ms": percentile(all_latencies, 50),
        "p90_latency_ms": percentile(all_latencies, 90),
        "first_ten_avg_latency_ms": _mean(first_ten),
        "last_ten_avg_latency_ms": _mean(last_ten),
        "failures": failures,
    }


def _run_adversarial_suite(
    client: Any,
    app: Any | None,
    root: Path,
    world_path: Path,
    edge_cases_path: Path,
    *,
    mode_label: str,
    model_label: str,
) -> dict[str, Any]:
    cases = [
        json.loads(line)
        for line in edge_cases_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    passed = 0
    rule_violations = 0
    latencies: list[float] = []
    long_latencies: list[float] = []
    failures: list[dict[str, Any]] = []

    for case in cases:
        sid = case["session_id"]
        if case.get("reset"):
            client.post("/api/new", json={"session_id": sid})

        status_code, body, lat_ms = _http_post_turn(client, sid, case["input"])
        latencies.append(lat_ms)
        if case.get("category") == "long_session":
            long_latencies.append(lat_ms)

        if status_code != 200:
            failures.append({"id": case["id"], "status": status_code, "body": body})
            continue

        if app is not None:
            try:
                _verify_invariants_via_app(app, sid)
            except Exception as exc:
                rule_violations += 1
                failures.append({"id": case["id"], "reason": f"Invariant violation: {exc}"})
                continue

        ok = True
        err_reasons: list[str] = []
        state = body.get("state", {})
        actions = body.get("actions", [])

        for field, key in (
            ("expect_room", "room"),
            ("expect_status", "status"),
            ("expect_coins", "coins"),
            ("expect_health", "health"),
            ("expect_inventory", "inventory"),
        ):
            if field in case and state.get(key) != case[field]:
                ok = False
                err_reasons.append(f"{key}={state.get(key)} != {case[field]}")

        if "expect_flags" in case:
            for fk, fv in case["expect_flags"].items():
                if (state.get("flags") or {}).get(fk) != fv:
                    ok = False
                    err_reasons.append(f"flag {fk}={(state.get('flags') or {}).get(fk)} != {fv}")

        if case.get("expect_no_actions") and len(actions) != 0:
            ok = False
            err_reasons.append(f"expected 0 actions, got {len(actions)}")

        if "expect_actions" in case:
            exp = case["expect_actions"]
            if len(actions) != len(exp) or not all(_action_matches(a, e) for a, e in zip(actions, exp)):
                ok = False
                err_reasons.append(f"actions mismatch: got {actions}, expected {exp}")

        if ok:
            passed += 1
        else:
            failures.append({"id": case["id"], "reasons": err_reasons})

    # Additional HTTP failure-mode adversarial checks (malformed model output, timeout, HTTP 400/404)
    extra_checks: list[tuple[str, bool]] = []
    r_404 = client.post("/api/turn", json={"session_id": "nonexistent_eval_sess", "input": "look"})
    extra_checks.append(("adv_http_unknown_session_404", r_404.status_code == 404))
    r_400 = client.post("/api/turn", content="{bad", headers={"Content-Type": "application/json"})
    extra_checks.append(("adv_http_malformed_json_400", r_400.status_code == 400))

    with tempfile.TemporaryDirectory() as tmp2:
        w2 = Path(tmp2)
        cfg_llm = _build_eval_settings(root, w2, world_path=world_path, mock_llm=False)

        def bad_llm(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"choices": [{"message": {"content": "{not json"}}]})

        app_bad = create_app(cfg_llm, llm_transport=httpx.MockTransport(bad_llm))
        with TestClient(app_bad) as c_bad:
            c_bad.post("/api/new", json={"session_id": "m1"})
            r_bad = c_bad.post("/api/turn", json={"session_id": "m1", "input": "go east"})
            s_after = c_bad.get("/api/sessions/m1").json()["state"]
            extra_checks.append(("adv_http_malformed_model_503", r_bad.status_code == 503 and s_after["room"] == "harbor_gate"))

        def timeout_llm(_req: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timeout", request=_req)

        app_to = create_app(cfg_llm, llm_transport=httpx.MockTransport(timeout_llm))
        with TestClient(app_to) as c_to:
            c_to.post("/api/new", json={"session_id": "m2"})
            r_to = c_to.post("/api/turn", json={"session_id": "m2", "input": "go east"})
            s_after = c_to.get("/api/sessions/m2").json()["state"]
            extra_checks.append(("adv_http_model_timeout_503", r_to.status_code == 503 and s_after["room"] == "harbor_gate"))

    total_cases = len(cases) + len(extra_checks)
    for chk_id, chk_ok in extra_checks:
        if chk_ok:
            passed += 1
        else:
            failures.append({"id": chk_id, "reason": "HTTP adversarial check failed"})

    first_ten = long_latencies[:10]
    last_ten = long_latencies[-10:] if len(long_latencies) >= 10 else long_latencies

    return {
        "status": "completed",
        "mode": mode_label,
        "model": model_label,
        "total_cases": total_cases,
        "passed_cases": passed,
        "pass_rate": round(passed / total_cases, 4) if total_cases else 0.0,
        "rule_violations": rule_violations,
        "p50_latency_ms": percentile(latencies, 50),
        "p90_latency_ms": percentile(latencies, 90),
        "first_ten_avg_latency_ms": _mean(first_ten),
        "last_ten_avg_latency_ms": _mean(last_ten),
        "failures": failures,
    }


def run_evaluation(
    root: Path | None = None,
    *,
    output_path: Path | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Run candidate-authored & adversarial evaluations over HTTP and write JSON report."""
    project_root = (root or Path(__file__).resolve().parent.parent).resolve()
    cfg = Settings.from_env(root=project_root)

    mode_label = "mock" if cfg.mock_llm else "llm"
    model_label = "mock-deterministic" if cfg.mock_llm else cfg.llm_model
    sample_sessions_path = project_root / "eval" / "sample_sessions.jsonl"
    walkthrough_path = project_root / "eval" / "walkthrough.txt"
    edge_cases_path = project_root / "eval" / "edge_cases.jsonl"

    if base_url:
        with httpx.Client(base_url=base_url.rstrip("/"), timeout=30.0) as client:
            health = client.get("/api/health")
            health.raise_for_status()
            cand_res = _run_candidate_authored_suite(
                client,
                None,
                sample_sessions_path,
                walkthrough_path,
                mode_label=mode_label,
                model_label=model_label,
            )
            adv_res = _run_adversarial_suite(
                client,
                None,
                project_root,
                cfg.world_path,
                edge_cases_path,
                mode_label=mode_label,
                model_label=model_label,
            )
    else:
        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp)
            eval_cfg = _build_eval_settings(
                project_root,
                work_dir,
                world_path=cfg.world_path,
                mock_llm=cfg.mock_llm,
            )
            app = create_app(eval_cfg)
            with TestClient(app) as client:
                health = client.get("/api/health")
                health.raise_for_status()
                cand_res = _run_candidate_authored_suite(
                    client,
                    app,
                    sample_sessions_path,
                    walkthrough_path,
                    mode_label=mode_label,
                    model_label=model_label,
                )
                adv_res = _run_adversarial_suite(
                    client,
                    app,
                    project_root,
                    eval_cfg.world_path,
                    edge_cases_path,
                    mode_label=mode_label,
                    model_label=model_label,
                )

    official_res = {
        "status": "unavailable_not_supplied",
        "note": "Official PeopleHum candidate-specific starter kit files were not supplied; all evaluations above ran against candidate-authored fallback world.yaml, sample_sessions.jsonl, and walkthrough.txt.",
        "action_accuracy": None,
        "rule_violations": None,
        "state_match_rate": None,
        "walkthrough_success": None,
        "p50_latency_ms": None,
        "p90_latency_ms": None,
        "first_ten_avg_latency_ms": None,
        "last_ten_avg_latency_ms": None,
    }

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "transport": f"external_http:{base_url}" if base_url else "in_process_http_asgi_testclient",
        "pipeline_mode": mode_label,
        "model": model_label,
        "candidate_authored_evaluation": cand_res,
        "adversarial_evaluation": adv_res,
        "official_starter_kit_evaluation": official_res,
    }

    target = output_path or (project_root / "eval" / "results" / "eval_results.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def _critical_gates_passed(report: dict[str, Any]) -> bool:
    cand = report["candidate_authored_evaluation"]
    adv = report["adversarial_evaluation"]
    if cand.get("status") != "completed":
        return False
    if cand.get("rule_violations", 1) > 0:
        return False
    if cand.get("walkthrough_success") is not True:
        return False
    if (cand.get("action_accuracy") or 0.0) < 0.90:
        return False
    if adv.get("rule_violations", 1) > 0:
        return False
    if adv.get("passed_cases", 0) != adv.get("total_cases", -1):
        return False
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run LANTERN HTTP evaluation suites.")
    parser.add_argument("--base-url", default=None, help="Optional running server URL (e.g. http://127.0.0.1:8000)")
    args = parser.parse_args()

    result = run_evaluation(base_url=args.base_url)
    print(json.dumps(result, indent=2))
    if not _critical_gates_passed(result):
        sys.exit(1)
