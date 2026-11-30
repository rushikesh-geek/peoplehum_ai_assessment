"""Strict action types and execution result contracts.

Exactly eight action types are permitted by the assessment specification:
move, take, drop, use, talk, trade, look, inventory.
"""

from __future__ import annotations

from enum import Enum
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field


class ActionType(str, Enum):
    """Enumeration of the eight permitted game actions."""

    MOVE = "move"
    TAKE = "take"
    DROP = "drop"
    USE = "use"
    TALK = "talk"
    TRADE = "trade"
    LOOK = "look"
    INVENTORY = "inventory"


class _StrictModel(BaseModel):
    """Base model forbidding unexpected fields from untrusted AI outputs."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class MoveAction(_StrictModel):
    type: Literal[ActionType.MOVE] = ActionType.MOVE
    direction: str = Field(..., min_length=1, max_length=64)


class TakeAction(_StrictModel):
    type: Literal[ActionType.TAKE] = ActionType.TAKE
    item: str = Field(..., min_length=1, max_length=64)


class DropAction(_StrictModel):
    type: Literal[ActionType.DROP] = ActionType.DROP
    item: str = Field(..., min_length=1, max_length=64)


class UseAction(_StrictModel):
    type: Literal[ActionType.USE] = ActionType.USE
    item: str = Field(..., min_length=1, max_length=64)
    target: str | None = Field(default=None, max_length=64)


class TalkAction(_StrictModel):
    type: Literal[ActionType.TALK] = ActionType.TALK
    npc: str = Field(..., min_length=1, max_length=64)
    topic: str | None = Field(default=None, max_length=64)


class TradeOperation(str, Enum):
    BUY = "buy"
    SELL = "sell"


class TradeAction(_StrictModel):
    type: Literal[ActionType.TRADE] = ActionType.TRADE
    npc: str = Field(..., min_length=1, max_length=64)
    operation: TradeOperation
    item: str = Field(..., min_length=1, max_length=64)
    quantity: int = Field(default=1, ge=1, le=1)


class LookAction(_StrictModel):
    type: Literal[ActionType.LOOK] = ActionType.LOOK
    target: str | None = Field(default=None, max_length=64)


class InventoryAction(_StrictModel):
    type: Literal[ActionType.INVENTORY] = ActionType.INVENTORY


GameAction = Annotated[
    Union[
        MoveAction,
        TakeAction,
        DropAction,
        UseAction,
        TalkAction,
        TradeAction,
        LookAction,
        InventoryAction,
    ],
    Field(discriminator="type"),
]


class ActionExecutionResult(BaseModel):
    """Structured deterministic outcome of executing a single validated action."""

    model_config = ConfigDict(extra="forbid")

    type: ActionType
    args: dict[str, Any] = Field(default_factory=dict)
    valid: bool
    reason: str
    message: str
    state_changes: dict[str, Any] = Field(default_factory=dict)
    events: list[str] = Field(default_factory=list)


def action_args_dict(action: GameAction) -> dict[str, Any]:
    """Return canonical arguments dictionary excluding the action type field."""
    dumped = action.model_dump(mode="json")
    dumped.pop("type", None)
    return dumped
