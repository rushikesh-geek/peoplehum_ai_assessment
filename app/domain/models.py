"""Declarative data-driven world schema definitions."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


class _WorldBase(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WorldMetadata(_WorldBase):
    title: str = Field(..., min_length=1)
    subtitle: str = ""
    authoritative: bool = True
    fixture_warning: str | None = None
    version: str = "1.0"
    intro_narration: str = Field(..., min_length=1)


class WorldRules(_WorldBase):
    inventory_capacity: int = Field(default=5, ge=1, le=50)
    min_health: int = Field(default=0, ge=0)
    max_health: int = Field(default=10, ge=1)
    default_unlock_mode: Literal["on_use", "auto_with_key", "either"] = "either"
    consumes_key_on_unlock: bool = False
    default_sell_price_ratio: float = Field(default=0.5, ge=0.0, le=1.0)
    sell_price_rounding: Literal["floor", "half_up"] = "floor"


class InitialStateDef(_WorldBase):
    room: str = Field(..., min_length=1)
    inventory: list[str] = Field(default_factory=list)
    health: int = Field(default=10, ge=0)
    coins: int = Field(default=5, ge=0)
    flags: dict[str, bool | int | str] = Field(default_factory=dict)
    status: Literal["playing"] = "playing"


class ExitDef(_WorldBase):
    target_room: str = Field(..., min_length=1)
    description: str = ""
    locked: bool = False
    key_item: str | None = None
    unlock_mode: Literal["on_use", "auto_with_key", "either"] | None = None
    unlock_flag: str | None = None
    required_flag: str | None = None
    door_id: str | None = None
    bidirectional_unlock: bool = True
    blocked_message: str = "The way is locked."


class RoomEffectDef(_WorldBase):
    id: str = Field(..., min_length=1)
    trigger: Literal["on_enter"] = "on_enter"
    once: bool = True
    required_flag: str | None = None
    unless_flag: str | None = None
    unless_item: str | None = None
    health_delta: int = 0
    set_flags: dict[str, bool | int | str] = Field(default_factory=dict)
    message: str = Field(..., min_length=1)


class RoomDef(_WorldBase):
    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    chapter: str = ""
    description: str = Field(..., min_length=1)
    exits: dict[str, ExitDef] = Field(default_factory=dict)
    items: list[str] = Field(default_factory=list)
    npcs: list[str] = Field(default_factory=list)
    effects: list[RoomEffectDef] = Field(default_factory=list)


class ItemUseRuleDef(_WorldBase):
    id: str = Field(default="default")
    target: str | None = None
    allowed_rooms: list[str] | None = None
    required_flags: dict[str, bool | int | str] = Field(default_factory=dict)
    required_items: list[str] = Field(default_factory=list)
    unlocks_exit: dict[str, str] | None = None  # {"room": ..., "direction": ...}
    unlocks_matching_locked_exit: bool = False
    health_delta: int = 0
    set_flags: dict[str, bool | int | str] = Field(default_factory=dict)
    consumes_item: bool | None = None
    message: str = Field(..., min_length=1)
    already_used_flag: str | None = None
    already_used_message: str | None = None


class ItemDef(_WorldBase):
    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    aliases: list[str] = Field(default_factory=list)
    description: str = Field(..., min_length=1)
    portable: bool = True
    consumable: bool = False
    value: int = Field(default=0, ge=0)
    use_rules: list[ItemUseRuleDef] = Field(default_factory=list)


class DialogueTopicDef(_WorldBase):
    aliases: list[str] = Field(default_factory=list)
    required_flags: dict[str, bool | int | str] = Field(default_factory=dict)
    required_items: list[str] = Field(default_factory=list)
    response: str = Field(..., min_length=1)
    set_flags: dict[str, bool | int | str] = Field(default_factory=dict)


class StockEntryDef(_WorldBase):
    item: str = Field(..., min_length=1)
    price: int = Field(..., ge=0)


class NPCDef(_WorldBase):
    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    aliases: list[str] = Field(default_factory=list)
    room: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    greeting: str = Field(..., min_length=1)
    topics: dict[str, DialogueTopicDef] = Field(default_factory=dict)
    is_merchant: bool = False
    stock: list[StockEntryDef] = Field(default_factory=list)
    buys_items: bool = False
    buy_prices: dict[str, int] = Field(default_factory=dict)


class WinConditionDef(_WorldBase):
    id: str = Field(..., min_length=1)
    room: str | None = None
    required_flags: dict[str, bool | int | str] = Field(default_factory=dict)
    required_items: list[str] = Field(default_factory=list)
    description: str = ""
    victory_narration: str = Field(..., min_length=1)


class LoseConditionDef(_WorldBase):
    id: str = Field(..., min_length=1)
    room: str | None = None
    required_flags: dict[str, bool | int | str] = Field(default_factory=dict)
    max_health: int | None = None
    defeat_narration: str = Field(..., min_length=1)


class WorldDefinition(_WorldBase):
    metadata: WorldMetadata
    rules: WorldRules = Field(default_factory=WorldRules)
    initial_state: InitialStateDef
    rooms: dict[str, RoomDef]
    items: dict[str, ItemDef] = Field(default_factory=dict)
    npcs: dict[str, NPCDef] = Field(default_factory=dict)
    win_conditions: list[WinConditionDef] = Field(..., min_length=1)
    lose_conditions: list[LoseConditionDef] = Field(default_factory=list)
    default_defeat_narration: str = "Your strength fades and the journey ends."
    is_non_authoritative_fixture: bool = False
    source_path: str = ""
