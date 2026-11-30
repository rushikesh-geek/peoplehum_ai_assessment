"""Integration tests for transactional SQLite persistence, restart recovery, and turn service."""

from __future__ import annotations

from pathlib import Path
import httpx
import pytest

from app.api.dependencies import build_runtime_container
from app.config import Settings
from app.domain.exceptions import (
    InvalidRequestError,
    ModelOutputError,
    ModelUnavailableError,
    SaveLoadError,
    SessionNotFoundError,
)


def _make_settings(tmp_path: Path, fixtures_dir: Path, *, mock_llm: bool = True) -> Settings:
    db_file = tmp_path / "game.db"
    trace_file = tmp_path / "turns.jsonl"
    return Settings(
        project_root=tmp_path,
        app_host="127.0.0.1",
        app_port=8000,
        log_level="WARNING",
        world_path=tmp_path / "missing_world.yaml",
        rules_path=tmp_path / "RULES.md",
        allow_dev_fixture=True,
        dev_fixture_world_path=fixtures_dir / "dev_non_authoritative_world.yaml",
        mock_llm=mock_llm,
        llm_base_url="http://localhost:11434/v1",
        llm_model="qwen3:4b",
        llm_api_key="none",
        llm_timeout_seconds=5.0,
        llm_max_retries=1,
        llm_max_response_bytes=65536,
        llm_disable_thinking=True,
        llm_temperature=0.2,
        database_url=f"sqlite:///{db_file.as_posix()}",
        trace_log_path=trace_file,
        max_input_chars=500,
        max_actions_per_turn=5,
        history_window_turns=4,
    )


def test_session_persists_across_restart_and_isolates_sessions(
    tmp_path: Path, fixtures_dir: Path
) -> None:
    cfg = _make_settings(tmp_path, fixtures_dir, mock_llm=True)
    container1 = build_runtime_container(cfg)

    s1 = container1.service.new_game("g1")
    s2 = container1.service.new_game("g2")
    assert s1.room == "courtyard"
    assert s2.room == "courtyard"

    t1 = container1.service.process_turn("g1", "take torn note and go east")
    assert t1.state.room == "alcove"
    assert "torn_note" in t1.state.inventory

    # Simulate full application restart with a fresh container reading the same SQLite DB
    container2 = build_runtime_container(cfg)
    details_g1 = container2.service.get_session_details("g1")
    details_g2 = container2.service.get_session_details("g2")

    assert details_g1["state"]["room"] == "alcove"
    assert "torn_note" in details_g1["state"]["inventory"]
    assert details_g2["state"]["room"] == "courtyard"
    assert details_g2["state"]["inventory"] == []

    # JSONL trace log written cleanly
    trace_lines = cfg.trace_log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(trace_lines) >= 1


def test_save_and_load_slots_across_restarts(tmp_path: Path, fixtures_dir: Path) -> None:
    cfg = _make_settings(tmp_path, fixtures_dir, mock_llm=True)
    c1 = build_runtime_container(cfg)
    c1.service.new_game("live")
    c1.service.process_turn("live", "go east and buy wool cloak")

    saved = c1.service.save_game(
        session_id="live",
        slot_name="before_cellar",
        narrative_history=[{"role": "narrator", "text": "You bought the wool cloak."}],
    )
    assert saved["slot_name"] == "before_cellar"
    assert saved["coins"] == 2

    # Mutate live session further (enter cellar, spend coins, etc.)
    c1.service.process_turn("live", "go west")
    c1.service.process_turn("live", "go north")
    assert c1.service.get_session_details("live")["state"]["room"] == "cellar"

    # Restart and load saved slot into live session
    c2 = build_runtime_container(cfg)
    saves = c2.service.list_saves()
    assert len(saves) == 1
    assert saves[0]["slot_name"] == "before_cellar"

    loaded = c2.service.load_game(slot_name="before_cellar", session_id="live")
    assert loaded["state"]["room"] == "alcove"
    assert loaded["state"]["coins"] == 2
    assert "wool_cloak" in loaded["state"]["inventory"]
    assert loaded["narrative_history"][0]["text"] == "You bought the wool cloak."

    with pytest.raises(SaveLoadError):
        c2.service.load_game(slot_name="missing_slot", session_id="live")


def test_model_timeout_and_malformed_output_leave_state_untouched(
    tmp_path: Path, fixtures_dir: Path
) -> None:
    cfg = _make_settings(tmp_path, fixtures_dir, mock_llm=False)

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    c_timeout = build_runtime_container(cfg, llm_transport=httpx.MockTransport(timeout_handler))
    c_timeout.service.new_game("g1")

    with pytest.raises(ModelUnavailableError):
        c_timeout.service.process_turn("g1", "go east")

    # Verify DB state completely untouched
    details = c_timeout.service.get_session_details("g1")
    assert details["state"]["room"] == "courtyard"
    assert details["turn_count"] == 0

    def bad_json_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "{bad json"}}]})

    c_bad = build_runtime_container(cfg, llm_transport=httpx.MockTransport(bad_json_handler))
    with pytest.raises(ModelOutputError):
        c_bad.service.process_turn("g1", "go east")

    assert c_bad.service.get_session_details("g1")["turn_count"] == 0


def test_unknown_session_and_invalid_input_errors(tmp_path: Path, fixtures_dir: Path) -> None:
    cfg = _make_settings(tmp_path, fixtures_dir, mock_llm=True)
    c = build_runtime_container(cfg)

    with pytest.raises(SessionNotFoundError):
        c.service.process_turn("no_such_session", "look")

    c.service.new_game("s1")
    with pytest.raises(InvalidRequestError):
        c.service.process_turn("s1", "   ")


def test_mock_end_to_end_win_walkthrough_and_post_terminal_freeze(
    tmp_path: Path, fixtures_dir: Path
) -> None:
    cfg = _make_settings(tmp_path, fixtures_dir, mock_llm=True)
    c = build_runtime_container(cfg)
    c.service.new_game("win_run")

    commands = [
        "go east",
        "talk to tomas about cellar",
        "buy wool cloak",
        "go west and go north",
        "take brass key",
        "go south",
        "go east",
        "drop wool cloak",
        "take copper compass",
        "sell copper compass",
        "buy signal flint",
        "go west",
        "use brass key",
        "go west and go up",
        "use signal flint",
    ]
    last_out = None
    for cmd in commands:
        last_out = c.service.process_turn("win_run", cmd)

    assert last_out is not None
    assert last_out.state.status == "won"
    assert last_out.state.room == "belfry"

    # Subsequent turn on already-ended game makes zero state changes
    after_end = c.service.process_turn("win_run", "go down")
    assert after_end.actions == []
    assert after_end.state.status == "won"
    assert after_end.state.room == "belfry"
