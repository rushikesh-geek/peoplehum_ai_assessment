"""Centralized game-state invariant verification."""

from __future__ import annotations

from collections import Counter

from app.domain.exceptions import InvariantViolationError
from app.domain.models import ExitDef, WorldDefinition
from app.domain.state import GameState


def door_identifier(room_id: str, direction: str, exit_def: ExitDef) -> str:
    """Return canonical identifier for a door or directional exit."""
    if exit_def.door_id:
        return f"door:{exit_def.door_id}"
    return f"exit:{room_id}:{direction}"


def valid_door_identifiers(world: WorldDefinition) -> set[str]:
    """Return all valid canonical door identifiers defined in the world."""
    ids: set[str] = set()
    for room_id, room in world.rooms.items():
        for direction, exit_def in room.exits.items():
            ids.add(door_identifier(room_id, direction, exit_def))
    return ids


class InvariantChecker:
    """Verifies all structural and conservation invariants on GameState."""

    @staticmethod
    def verify(state: GameState, world: WorldDefinition) -> None:
        """Assert that state satisfies all invariants against world; raise on violation."""
        if state.room not in world.rooms:
            raise InvariantViolationError(f"Current room '{state.room}' does not exist in world.")

        if state.status not in {"playing", "won", "lost"}:
            raise InvariantViolationError(f"Invalid game status '{state.status}'.")

        rules = world.rules
        if not (rules.min_health <= state.health <= rules.max_health):
            raise InvariantViolationError(
                f"Health {state.health} outside bounds [{rules.min_health}, {rules.max_health}]."
            )

        if state.health <= rules.min_health and state.status != "lost":
            raise InvariantViolationError(
                f"Health is at/below minimum ({state.health}) but status is '{state.status}', expected 'lost'."
            )

        if state.coins < 0:
            raise InvariantViolationError(f"Coins cannot be negative (got {state.coins}).")

        if len(state.inventory) > rules.inventory_capacity:
            raise InvariantViolationError(
                f"Inventory length {len(state.inventory)} exceeds capacity {rules.inventory_capacity}."
            )

        if len(set(state.inventory)) != len(state.inventory):
            raise InvariantViolationError("Duplicate item detected in player inventory.")

        # Validate room_items keys match world rooms
        if set(state.room_items.keys()) != set(world.rooms.keys()):
            raise InvariantViolationError("State room_items keys do not match world rooms.")

        # Validate npc_stock keys match world npcs
        if set(state.npc_stock.keys()) != set(world.npcs.keys()):
            raise InvariantViolationError("State npc_stock keys do not match world NPCs.")

        # Validate unlocked doors
        known_doors = valid_door_identifiers(world)
        for door_id in state.unlocked_doors:
            if door_id not in known_doors:
                raise InvariantViolationError(f"Unknown unlocked door identifier '{door_id}'.")

        if len(set(state.unlocked_doors)) != len(state.unlocked_doors):
            raise InvariantViolationError("Duplicate unlocked door entry detected.")

        # Item conservation across inventory, room_items, npc_stock, and consumed_items
        locations: Counter[str] = Counter()
        for item_id in state.inventory:
            if item_id not in world.items:
                raise InvariantViolationError(f"Unknown item '{item_id}' in inventory.")
            locations[item_id] += 1

        for room_id, items in state.room_items.items():
            for item_id in items:
                if item_id not in world.items:
                    raise InvariantViolationError(
                        f"Unknown item '{item_id}' in room '{room_id}'."
                    )
                locations[item_id] += 1

        for npc_id, items in state.npc_stock.items():
            for item_id in items:
                if item_id not in world.items:
                    raise InvariantViolationError(
                        f"Unknown item '{item_id}' in NPC '{npc_id}' stock."
                    )
                locations[item_id] += 1

        if len(set(state.consumed_items)) != len(state.consumed_items):
            raise InvariantViolationError("Duplicate item detected in consumed_items.")

        for item_id in state.consumed_items:
            if item_id not in world.items:
                raise InvariantViolationError(f"Unknown consumed item '{item_id}'.")
            if not world.items[item_id].consumable:
                raise InvariantViolationError(
                    f"Non-consumable item '{item_id}' recorded in consumed_items."
                )
            locations[item_id] += 1

        for item_id in world.items:
            count = locations.get(item_id, 0)
            if count != 1:
                raise InvariantViolationError(
                    f"Item conservation violated for '{item_id}': found in {count} locations (expected 1)."
                )
