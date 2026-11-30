"""Full HTTP contract integration tests using FastAPI TestClient."""

from __future__ import annotations

from pathlib import Path
import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _make_settings(tmp_path: Path, fixtures_dir: Path, *, mock_llm: bool = True) -> Settings:
    return Settings(
        project_root=Path(__file__).resolve().parent.parent.parent,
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
        llm_max_retries=0,
        llm_max_response_bytes=65536,
        llm_disable_thinking=True,
        llm_temperature=0.2,
        database_url=f"sqlite:///{(tmp_path / 'http_test.db').as_posix()}",
        trace_log_path=tmp_path / "http_turns.jsonl",
        max_input_chars=500,
        max_actions_per_turn=5,
        history_window_turns=4,
    )


def test_exact_assessment_http_contracts(tmp_path: Path, fixtures_dir: Path) -> None:
    cfg = _make_settings(tmp_path, fixtures_dir, mock_llm=True)
    app = create_app(cfg)

    with TestClient(app) as client:
        # GET /api/health
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json() == {"ok": True}

        # POST /api/new
        n = client.post("/api/new", json={"session_id": "g1"})
        assert n.status_code == 200
        new_body = n.json()
        assert set(new_body.keys()) == {"state"}
        assert set(new_body["state"].keys()) == {"room", "inventory", "health", "coins", "flags", "status"}
        assert new_body["state"]["status"] == "playing"

        # POST /api/turn valid
        t = client.post("/api/turn", json={"session_id": "g1", "input": "go east"})
        assert t.status_code == 200
        tb = t.json()
        assert set(tb.keys()) == {"narration", "actions", "needs_clarification", "state"}
        assert tb["needs_clarification"] is False
        assert tb["actions"][0]["valid"] is True
        assert tb["state"]["room"] == "alcove"

        # POST /api/turn invalid action -> 200 with valid=false
        inv = client.post("/api/turn", json={"session_id": "g1", "input": "go north"})
        assert inv.status_code == 200
        assert inv.json()["actions"][0]["valid"] is False

        # Unknown session -> 404
        unk = client.post("/api/turn", json={"session_id": "ghost_session", "input": "look"})
        assert unk.status_code == 404

        # Missing fields -> 400
        bad_fields = client.post("/api/turn", json={"session_id": "g1"})
        assert bad_fields.status_code == 400

        # Malformed JSON -> 400
        malformed = client.post(
            "/api/turn",
            content="{not valid json",
            headers={"Content-Type": "application/json"},
        )
        assert malformed.status_code == 400

        # UI status, session inspect, save & load HTTP endpoints
        st = client.get("/api/status")
        assert st.status_code == 200
        assert st.json()["mode"] == "mock"
        assert st.json()["is_non_authoritative_fixture"] is True

        sess = client.get("/api/sessions/g1")
        assert sess.status_code == 200
        assert sess.json()["room_info"]["id"] == "alcove"
        assert len(sess.json()["traces"]) >= 2

        sv = client.post(
            "/api/saves",
            json={
                "session_id": "g1",
                "slot_name": "alcove_checkpoint",
                "narrative_history": [{"kind": "narrator", "text": "Saved in alcove."}],
            },
        )
        assert sv.status_code == 200
        assert sv.json()["saved"]["slot_name"] == "alcove_checkpoint"

        client.post("/api/new", json={"session_id": "g1"})
        assert client.get("/api/sessions/g1").json()["state"]["room"] == "courtyard"

        ld = client.post("/api/loads", json={"slot_name": "alcove_checkpoint", "session_id": "g1"})
        assert ld.status_code == 200
        assert ld.json()["state"]["room"] == "alcove"
        assert ld.json()["narrative_history"][0]["text"] == "Saved in alcove."


def test_http_model_timeout_returns_503_with_unchanged_state(
    tmp_path: Path, fixtures_dir: Path
) -> None:
    cfg = _make_settings(tmp_path, fixtures_dir, mock_llm=False)

    def timeout_transport(_req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=_req)

    app = create_app(cfg, llm_transport=httpx.MockTransport(timeout_transport))
    with TestClient(app) as client:
        client.post("/api/new", json={"session_id": "t503"})
        r = client.post("/api/turn", json={"session_id": "t503", "input": "go east"})
        assert r.status_code == 503

        s = client.get("/api/sessions/t503")
        assert s.status_code == 200
        assert s.json()["state"]["room"] == "courtyard"


def test_frontend_static_assets_served(tmp_path: Path, fixtures_dir: Path) -> None:
    cfg = _make_settings(tmp_path, fixtures_dir, mock_llm=True)
    app = create_app(cfg)
    with TestClient(app) as client:
        for asset_path in (
            "/",
            "/css/tokens.css",
            "/css/base.css",
            "/css/layout.css",
            "/css/components.css",
            "/css/responsive.css",
            "/js/game.js",
            "/js/api.js",
            "/js/ui.js",
            "/js/debug.js",
            "/js/state.js",
            "/assets/lantern-crest.svg",
        ):
            res = client.get(asset_path)
            assert res.status_code == 200, f"Failed loading frontend asset {asset_path}"
