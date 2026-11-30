"""Shared deterministic rule helpers, direction normalization, and terminal checks."""

from __future__ import annotations

from typing import Any

from app.domain.invariants import door_identifier
from app.domain.models import ExitDef, WorldDefinition
from app.domain.state import GameState


def unlock_exit_door(
    state: GameState,
    world: WorldDefinition,
    room_id: str,
    direction: str,
    exit_def: ExitDef,
) -> list[str]:
    """Unlock an exit (and any matching bidirectional reverse exit) idempotently.

    Returns the list of newly unlocked canonical door identifiers.
    """
    unlocked_now: list[str] = []
    primary_id = door_identifier(room_id, direction, exit_def)
    if primary_id not in state.unlocked_doors:
        state.unlocked_doors.append(primary_id)
        unlocked_now.append(primary_id)

    if exit_def.unlock_flag:
        state.flags[exit_def.unlock_flag] = True

    if exit_def.bidirectional_unlock and exit_def.door_id is None:
        dest_room = world.rooms.get(exit_def.target_room)
        if dest_room:
            for rev_dir, rev_exit in dest_room.exits.items():
                if (
                    rev_exit.target_room == room_id
                    and rev_exit.locked
                    and rev_exit.key_item == exit_def.key_item
                ):
                    rev_id = door_identifier(dest_room.id, rev_dir, rev_exit)
                    if rev_id not in state.unlocked_doors:
                        state.unlocked_doors.append(rev_id)
                        unlocked_now.append(rev_id)
                    if rev_exit.unlock_flag:
                        state.flags[rev_exit.unlock_flag] = True

    return unlocked_now

DIRECTION_ALIASES: dict[str, str] = {
    "n": "north",
    "s": "south",
    "e": "east",
    "w": "west",
    "u": "up",
    "d": "down",
    "ne": "northeast",
    "nw": "northwest",
    "se": "southeast",
    "sw": "southwest",
    "in": "enter",
    "out": "exit",
}


def normalize_direction(raw_direction: str, available_exits: dict[str, Any]) -> str:
    """Normalize common compass abbreviations only when matching available exit keys or standard directions."""
    cleaned = raw_direction.strip().lower()
    if cleaned in available_exits:
        return cleaned
    mapped = DIRECTION_ALIASES.get(cleaned, cleaned)
    return mapped


def flags_match(state: GameState, required_flags: dict[str, bool | int | str]) -> bool:
    """Return True iff every required flag equals its expected value in state.flags."""
    for flag_name, expected in required_flags.items():
        if state.flags.get(flag_name) != expected:
            return False
    return True


def apply_health_delta(state: GameState, world: WorldDefinition, delta: int) -> tuple[int, int, int]:
    """Apply delta to health clamped to [min_health, max_health]. Returns (before, after, actual_delta)."""
    before = state.health
    clamped = max(world.rules.min_health, min(world.rules.max_health, before + delta))
    state.health = clamped
    return before, clamped, clamped - before


def evaluate_terminal_state(state: GameState, world: WorldDefinition) -> tuple[str, str | None]:
    """Evaluate lose then win conditions deterministically. Returns (status, terminal_narration)."""
    if state.status != "playing":
        return state.status, None

    if state.health <= world.rules.min_health:
        state.status = "lost"
        return "lost", world.default_defeat_narration

    for lc in world.lose_conditions:
        if lc.room is not None and state.room != lc.room:
            continue
        if lc.max_health is not None and state.health > lc.max_health:
            continue
        if not flags_match(state, lc.required_flags):
            continue
        state.status = "lost"
        return "lost", lc.defeat_narration

    for wc in world.win_conditions:
        if wc.room is not None and state.room != wc.room:
            continue
        if not flags_match(state, wc.required_flags):
            continue
        if any(item_id not in state.inventory for item_id in wc.required_items):
            continue
        state.status = "won"
        return "won", wc.victory_narration

    return "playing", None
