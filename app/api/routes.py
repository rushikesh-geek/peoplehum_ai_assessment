"""FastAPI route definitions honoring exact assessment API contracts."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.api.dependencies import RuntimeContainer, get_runtime_container
from app.api.schemas import (
    HealthResponse,
    LoadGameRequest,
    NewGameRequest,
    NewGameResponse,
    SaveGameRequest,
    TurnRequest,
    TurnResponse,
)

router = APIRouter(prefix="/api", tags=["lantern"])


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Exact assessment health endpoint: returns {"ok": true}."""
    return HealthResponse(ok=True)


@router.post("/new", response_model=NewGameResponse)
def new_game(
    payload: NewGameRequest,
    container: RuntimeContainer = Depends(get_runtime_container),
) -> NewGameResponse:
    """Initialize or reset a game session with exact starting state."""
    state = container.service.new_game(payload.session_id)
    return NewGameResponse(state=state)


@router.post("/turn", response_model=TurnResponse)
def play_turn(
    payload: TurnRequest,
    container: RuntimeContainer = Depends(get_runtime_container),
) -> TurnResponse:
    """Process one player command through AI Parser -> Rule Engine -> Narrator."""
    result = container.service.process_turn(payload.session_id, payload.input)
    return TurnResponse(
        narration=result.narration,
        actions=result.actions,
        needs_clarification=result.needs_clarification,
        state=result.state,
    )


@router.get("/status")
def runtime_status(
    container: RuntimeContainer = Depends(get_runtime_container),
) -> dict[str, Any]:
    """Non-contract UI status metadata (model mode, world metadata, fixture status)."""
    cfg = container.settings
    world = container.world
    return {
        "mode": "mock" if cfg.mock_llm else "llm",
        "model": "mock-deterministic" if cfg.mock_llm else cfg.llm_model,
        "world_title": world.metadata.title,
        "world_subtitle": world.metadata.subtitle,
        "is_non_authoritative_fixture": world.is_non_authoritative_fixture,
        "fixture_warning": world.metadata.fixture_warning,
        "inventory_capacity": world.rules.inventory_capacity,
        "max_health": world.rules.max_health,
    }


@router.get("/sessions/{session_id}")
def get_session(
    session_id: str,
    container: RuntimeContainer = Depends(get_runtime_container),
) -> dict[str, Any]:
    """Return enriched session state, room info, and latest traces for the UI."""
    return container.service.get_session_details(session_id)


@router.get("/sessions/{session_id}/traces")
def get_session_traces(
    session_id: str,
    limit: int = 20,
    container: RuntimeContainer = Depends(get_runtime_container),
) -> dict[str, Any]:
    """Return genuine turn telemetry traces for the Developer Console."""
    bounded_limit = max(1, min(limit, 50))
    return {"session_id": session_id, "traces": container.service.get_traces(session_id, limit=bounded_limit)}


@router.get("/saves")
def list_saves(
    container: RuntimeContainer = Depends(get_runtime_container),
) -> dict[str, Any]:
    """List persisted named save slots."""
    return {"saves": container.service.list_saves()}


@router.post("/saves")
def create_save(
    payload: SaveGameRequest,
    container: RuntimeContainer = Depends(get_runtime_container),
) -> dict[str, Any]:
    """Save current session snapshot to a named slot."""
    saved = container.service.save_game(
        session_id=payload.session_id,
        slot_name=payload.slot_name,
        narrative_history=payload.narrative_history,
    )
    return {"saved": saved}


@router.post("/loads")
def load_save(
    payload: LoadGameRequest,
    container: RuntimeContainer = Depends(get_runtime_container),
) -> dict[str, Any]:
    """Load a named save slot into the target session."""
    return container.service.load_game(
        slot_name=payload.slot_name,
        session_id=payload.session_id,
    )


@router.delete("/saves/{slot_name}")
def remove_save(
    slot_name: str,
    container: RuntimeContainer = Depends(get_runtime_container),
) -> dict[str, Any]:
    """Delete a saved slot."""
    container.service.delete_save(slot_name)
    return {"deleted": slot_name}
