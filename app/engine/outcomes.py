"""Structured execution outcome models for the deterministic game engine."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.actions import ActionExecutionResult
from app.domain.state import GameState


@dataclass
class EngineTurnOutcome:
    """Complete deterministic result of running an action list against isolated state."""

    new_state: GameState
    results: list[ActionExecutionResult] = field(default_factory=list)
    halted_on_invalid: bool = False
    already_terminal: bool = False
    terminal_narration: str | None = None
    state_changed: bool = False
