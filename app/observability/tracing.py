"""Structured turn trace schema capturing parser, engine, and narrator telemetry."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class TurnTrace(BaseModel):
    """Complete genuine trace record emitted for every /api/turn request."""

    model_config = ConfigDict(extra="forbid")

    session_id: str
    turn_id: str = Field(default_factory=lambda: f"t-{uuid4().hex[:12]}")
    turn_number: int
    timestamp_utc: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    player_input: str
    model_id: str
    pipeline_mode: str  # "mock" | "llm"

    model_request_meta: dict[str, Any] = Field(default_factory=dict)
    raw_model_response: str = ""
    thinking_text: str | None = None

    parsed_actions: list[dict[str, Any]] = Field(default_factory=list)
    schema_validation: dict[str, Any] = Field(default_factory=dict)
    needs_clarification: bool = False
    clarification_question: str | None = None

    rule_engine_decisions: list[dict[str, Any]] = Field(default_factory=list)
    rejection_reasons: list[str] = Field(default_factory=list)
    state_transition_summary: dict[str, Any] = Field(default_factory=dict)

    state_before: dict[str, Any] = Field(default_factory=dict)
    state_after: dict[str, Any] = Field(default_factory=dict)

    parser_latency_ms: float = 0.0
    engine_latency_ms: float = 0.0
    narrator_latency_ms: float = 0.0
    total_latency_ms: float = 0.0

    narrator_meta: dict[str, Any] = Field(default_factory=dict)
    error_category: str | None = None
    error_detail: str | None = None
