"""Pydantic HTTP request and response contracts for LANTERN API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.domain.actions import ActionExecutionResult
from app.domain.state import PublicGameState


class _StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool = True


class NewGameRequest(_StrictRequest):
    session_id: str = Field(..., min_length=1, max_length=64)


class NewGameResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: PublicGameState


class TurnRequest(_StrictRequest):
    session_id: str = Field(..., min_length=1, max_length=64)
    input: str = Field(..., min_length=1)


class TurnResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    narration: str
    actions: list[ActionExecutionResult]
    needs_clarification: bool
    state: PublicGameState


class SaveGameRequest(_StrictRequest):
    session_id: str = Field(..., min_length=1, max_length=64)
    slot_name: str = Field(..., min_length=1, max_length=64)
    narrative_history: list[dict[str, Any]] = Field(default_factory=list)


class LoadGameRequest(_StrictRequest):
    slot_name: str = Field(..., min_length=1, max_length=64)
    session_id: str = Field(..., min_length=1, max_length=64)
