"""Runtime game state models and safe deep-copy isolation helpers."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.models import WorldDefinition


class TurnSummary(BaseModel):
    """Compact turn record kept in sliding context window for AI parser."""

    model_config = ConfigDict(extra="forbid")

    turn_number: int
    player_input: str
    actions: list[dict[str, Any]] = Field(default_factory=list)
    narration: str


class PublicGameState(BaseModel):
    """Exact state shape exposed on /api/new and /api/turn responses."""

    model_config = ConfigDict(extra="forbid")

    room: str
    inventory: list[str] = Field(default_factory=list)
    health: int
    coins: int
    flags: dict[str, bool | int | str] = Field(default_factory=dict)
    status: Literal["playing", "won", "lost"]


class GameState(BaseModel):
    """Complete authoritative internal game state persisted in SQLite."""

    model_config = ConfigDict(extra="forbid")

    room: str
    inventory: list[str] = Field(default_factory=list)
    health: int
    coins: int
    flags: dict[str, bool | int | str] = Field(default_factory=dict)
    status: Literal["playing", "won", "lost"] = "playing"

    unlocked_doors: list[str] = Field(default_factory=list)
    room_items: dict[str, list[str]] = Field(default_factory=dict)
    npc_stock: dict[str, list[str]] = Field(default_factory=dict)
    npc_prices: dict[str, dict[str, int]] = Field(default_factory=dict)
    consumed_items: list[str] = Field(default_factory=list)
    triggered_effects: list[str] = Field(default_factory=list)

    turn_count: int = 0
    recent_turns: list[TurnSummary] = Field(default_factory=list)
    last_narration: str = ""

    def to_public(self) -> PublicGameState:
        """Project internal state into the exact assessment API state shape."""
        return PublicGameState(
            room=self.room,
            inventory=list(self.inventory),
            health=self.health,
            coins=self.coins,
            flags=dict(self.flags),
            status=self.status,
        )

    def isolated_copy(self) -> "GameState":
        """Return a deep-copied state for isolated transactional turn execution."""
        return GameState.model_validate(deepcopy(self.model_dump(mode="python")))


def initial_state_from_world(world: WorldDefinition) -> GameState:
    """Construct the canonical starting GameState from a validated WorldDefinition."""
    init = world.initial_state
    room_items = {room_id: list(room.items) for room_id, room in world.rooms.items()}
    npc_stock = {
        npc_id: [entry.item for entry in npc.stock]
        for npc_id, npc in world.npcs.items()
    }
    npc_prices = {
        npc_id: {entry.item: entry.price for entry in npc.stock}
        for npc_id, npc in world.npcs.items()
    }
    return GameState(
        room=init.room,
        inventory=list(init.inventory),
        health=init.health,
        coins=init.coins,
        flags=dict(init.flags),
        status=init.status,
        unlocked_doors=[],
        room_items=room_items,
        npc_stock=npc_stock,
        npc_prices=npc_prices,
        consumed_items=[],
        triggered_effects=[],
        turn_count=0,
        recent_turns=[],
        last_narration=world.metadata.intro_narration,
    )
