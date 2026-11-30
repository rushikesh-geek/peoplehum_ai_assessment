"""Integration tests for process restarts, concurrency, DB rollback, and clean initialization."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import time
import httpx
import pytest

from app.api.dependencies import build_runtime_container
from app.config import Settings
from app.domain.invariants import InvariantChecker


def _settings_for_db(project_root: Path, db_path: Path, trace_path: Path) -> Settings:
    return Settings(
        project_root=project_root,
        app_host="127.0.0.1",
        app_port=8000,
        log_level="WARNING",
        world_path=project_root / "world.yaml",
        rules_path=project_root / "RULES.md",
        allow_dev_fixture=False,
        dev_fixture_world_path=project_root / "tests" / "fixtures" / "dev_non_authoritative_world.yaml",
        mock_llm=True,
        llm_base_url="http://localhost:11434/v1",
        llm_model="qwen3:4b",
        llm_api_key="none",
        llm_timeout_seconds=5.0,
        llm_max_retries=0,
        llm_max_response_bytes=65536,
        llm_disable_thinking=True,
        llm_temperature=0.2,
        database_url=f"sqlite:///{db_path.as_posix()}",
        trace_log_path=trace_path,
        max_input_chars=500,
        max_actions_per_turn=5,
        history_window_turns=4,
    )


def test_clean_directory_sqlite_init_and_transaction_rollback(
    project_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nested_db = tmp_path / "fresh_dir" / "sub" / "game.db"
    trace_file = tmp_path / "fresh_dir" / "turns.jsonl"
    cfg = _settings_for_db(project_root, nested_db, trace_file)

    container = build_runtime_container(cfg)
    try:
        assert nested_db.exists()
        s = container.service.new_game("rb_sess")
        assert s.room == "harbor_gate"

        # Inject a failure during SQLite commit_turn to prove rollback leaves state untouched
        def broken_commit(**_kwargs):
            raise RuntimeError("Simulated disk write failure during commit")

        monkeypatch.setattr(container.service._repo, "commit_turn", broken_commit)
        with pytest.raises(RuntimeError, match="Simulated disk write failure"):
            container.service.process_turn("rb_sess", "take tarnished compass and go east")

        monkeypatch.undo()
        after = container.service.get_session_details("rb_sess")
        assert after["state"]["room"] == "harbor_gate"
        assert after["state"]["inventory"] == []
        assert after["turn_count"] == 0
    finally:
        container.close()


def test_concurrent_requests_to_same_session_preserve_invariants(
    project_root: Path, tmp_path: Path
) -> None:
    cfg = _settings_for_db(project_root, tmp_path / "conc.db", tmp_path / "conc.jsonl")
    container = build_runtime_container(cfg)
    try:
        container.service.new_game("conc_1")
        commands = [
            "take driftwood ledger",
            "take tarnished compass",
            "look around",
            "inventory",
            "go east",
            "talk to maren",
            "take sea salt biscuit",
            "go west",
        ]

        def run_cmd(cmd: str) -> str:
            res = container.service.process_turn("conc_1", cmd)
            return res.state.status

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(run_cmd, commands))

        assert all(st == "playing" for st in statuses)
        persisted = container.service._repo.get_session_state("conc_1", container.world)
        InvariantChecker.verify(persisted, container.world)
    finally:
        container.close()


def _wait_server_up(base_url: str) -> None:
    for _ in range(40):
        try:
            r = httpx.get(f"{base_url}/api/health", timeout=1.0)
            if r.status_code == 200 and r.json() == {"ok": True}:
                return
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("Server failed to start within timeout")


def test_real_process_restart_save_load_and_session_isolation(
    project_root: Path, tmp_path: Path
) -> None:
    db_path = tmp_path / "restart.db"
    trace_path = tmp_path / "restart_traces.jsonl"
    port = 18123
    base_url = f"http://127.0.0.1:{port}"

    env = os.environ.copy()
    env["WORLD_PATH"] = str(project_root / "world.yaml")
    env["MOCK_LLM"] = "1"
    env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    env["TRACE_LOG_PATH"] = str(trace_path)
    env["LOG_LEVEL"] = "WARNING"

    def start_proc() -> subprocess.Popen:
        return subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(project_root),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

    p1 = start_proc()
    try:
        _wait_server_up(base_url)
        assert httpx.post(f"{base_url}/api/new", json={"session_id": "alpha"}, timeout=3.0).status_code == 200
        assert httpx.post(f"{base_url}/api/new", json={"session_id": "beta"}, timeout=3.0).status_code == 200

        t1 = httpx.post(
            f"{base_url}/api/turn",
            json={"session_id": "alpha", "input": "take tarnished compass and go east"},
            timeout=3.0,
        ).json()
        assert t1["state"]["room"] == "salt_market"
        assert t1["state"]["inventory"] == ["tarnished_compass"]

        t2 = httpx.post(
            f"{base_url}/api/turn",
            json={"session_id": "alpha", "input": "sell tarnished compass and buy oilskin coat"},
            timeout=3.0,
        ).json()
        assert t2["state"]["coins"] == 4
        assert t2["state"]["inventory"] == ["oilskin_coat"]

        sv = httpx.post(
            f"{base_url}/api/saves",
            json={
                "session_id": "alpha",
                "slot_name": "market_checkpoint",
                "narrative_history": [{"kind": "narrator", "text": "Bought oilskin coat."}],
            },
            timeout=3.0,
        )
        assert sv.status_code == 200
    finally:
        p1.terminate()
        try:
            p1.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p1.kill()

    # Start second independent server process against the same SQLite DB
    p2 = start_proc()
    try:
        _wait_server_up(base_url)
        # Verify active alpha & isolated beta survived restart
        alpha_det = httpx.get(f"{base_url}/api/sessions/alpha", timeout=3.0).json()
        beta_det = httpx.get(f"{base_url}/api/sessions/beta", timeout=3.0).json()
        assert alpha_det["state"]["room"] == "salt_market"
        assert alpha_det["state"]["coins"] == 4
        assert beta_det["state"]["room"] == "harbor_gate"
        assert beta_det["state"]["coins"] == 5
        assert beta_det["state"]["inventory"] == []

        # Load saved slot into fresh session gamma and continue playing
        ld = httpx.post(
            f"{base_url}/api/loads",
            json={"slot_name": "market_checkpoint", "session_id": "gamma"},
            timeout=3.0,
        )
        assert ld.status_code == 200
        loaded_state = ld.json()["state"]
        assert loaded_state["room"] == "salt_market"
        assert loaded_state["coins"] == 4
        assert loaded_state["inventory"] == ["oilskin_coat"]

        cont = httpx.post(
            f"{base_url}/api/turn",
            json={"session_id": "gamma", "input": "go west and go south"},
            timeout=3.0,
        ).json()
        assert cont["state"]["room"] == "tide_steps"
        assert cont["state"]["health"] == 10  # oilskin_coat protects!
    finally:
        p2.terminate()
        try:
            p2.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p2.kill()
