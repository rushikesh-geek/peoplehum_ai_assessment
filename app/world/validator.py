"""Referential integrity and semantic validation for WorldDefinition."""

from __future__ import annotations

from collections import Counter

from app.domain.exceptions import WorldValidationError
from app.domain.invariants import InvariantChecker
from app.domain.models import WorldDefinition
from app.domain.state import initial_state_from_world


def validate_world(world: WorldDefinition) -> None:
    """Validate every cross-reference, rule constraint, and initial conservation."""
    errors: list[str] = []

    if world.rules.min_health >= world.rules.max_health:
        errors.append("rules.min_health must be strictly less than rules.max_health.")

    if not world.rooms:
        errors.append("World must define at least one room.")

    # Validate room ID consistency & exits
    for room_key, room in world.rooms.items():
        if room_key != room.id:
            errors.append(f"Room key '{room_key}' does not match room.id '{room.id}'.")

        for direction, exit_def in room.exits.items():
            if exit_def.target_room not in world.rooms:
                errors.append(
                    f"Room '{room_key}' exit '{direction}' points to unknown room '{exit_def.target_room}'."
                )
            if exit_def.key_item is not None and exit_def.key_item not in world.items:
                errors.append(
                    f"Room '{room_key}' exit '{direction}' references unknown key_item '{exit_def.key_item}'."
                )
            if exit_def.locked and not exit_def.key_item and not exit_def.required_flag and not exit_def.unlock_flag:
                errors.append(
                    f"Room '{room_key}' exit '{direction}' is locked but defines no key_item, required_flag, or unlock_flag."
                )

        for item_id in room.items:
            if item_id not in world.items:
                errors.append(f"Room '{room_key}' places unknown item '{item_id}'.")

        for npc_id in room.npcs:
            if npc_id not in world.npcs:
                errors.append(f"Room '{room_key}' lists unknown NPC '{npc_id}'.")
            elif world.npcs[npc_id].room != room_key:
                errors.append(
                    f"Room '{room_key}' lists NPC '{npc_id}', but NPC room is '{world.npcs[npc_id].room}'."
                )

        for effect in room.effects:
            if effect.unless_item is not None and effect.unless_item not in world.items:
                errors.append(
                    f"Room '{room_key}' effect '{effect.id}' references unknown unless_item '{effect.unless_item}'."
                )

    # Validate items & item use rules
    for item_key, item in world.items.items():
        if item_key != item.id:
            errors.append(f"Item key '{item_key}' does not match item.id '{item.id}'.")

        for use_rule in item.use_rules:
            if use_rule.allowed_rooms:
                for r_id in use_rule.allowed_rooms:
                    if r_id not in world.rooms:
                        errors.append(
                            f"Item '{item_key}' use_rule '{use_rule.id}' references unknown room '{r_id}'."
                        )
            for req_item in use_rule.required_items:
                if req_item not in world.items:
                    errors.append(
                        f"Item '{item_key}' use_rule '{use_rule.id}' requires unknown item '{req_item}'."
                    )
            if use_rule.unlocks_exit is not None:
                u_room = use_rule.unlocks_exit.get("room")
                u_dir = use_rule.unlocks_exit.get("direction")
                if u_room not in world.rooms:
                    errors.append(
                        f"Item '{item_key}' use_rule '{use_rule.id}' unlocks unknown room '{u_room}'."
                    )
                elif u_dir not in world.rooms[u_room].exits:
                    errors.append(
                        f"Item '{item_key}' use_rule '{use_rule.id}' unlocks missing direction '{u_dir}' in room '{u_room}'."
                    )
            if use_rule.consumes_item and not item.consumable:
                errors.append(
                    f"Item '{item_key}' use_rule '{use_rule.id}' sets consumes_item=True but item.consumable is False."
                )

    # Validate NPCs, stock, and buy_prices
    for npc_key, npc in world.npcs.items():
        if npc_key != npc.id:
            errors.append(f"NPC key '{npc_key}' does not match npc.id '{npc.id}'.")
        if npc.room not in world.rooms:
            errors.append(f"NPC '{npc_key}' is placed in unknown room '{npc.room}'.")
        elif npc_key not in world.rooms[npc.room].npcs:
            errors.append(
                f"NPC '{npc_key}' says room '{npc.room}', but room.npcs does not list '{npc_key}'."
            )

        stock_counts: Counter[str] = Counter()
        for entry in npc.stock:
            if entry.item not in world.items:
                errors.append(f"NPC '{npc_key}' stock references unknown item '{entry.item}'.")
            stock_counts[entry.item] += 1
        for item_id, cnt in stock_counts.items():
            if cnt > 1:
                errors.append(f"NPC '{npc_key}' stock lists duplicate item '{item_id}'.")

        for item_id, price in npc.buy_prices.items():
            if item_id not in world.items:
                errors.append(f"NPC '{npc_key}' buy_prices references unknown item '{item_id}'.")
            if price < 0:
                errors.append(f"NPC '{npc_key}' buy_prices for '{item_id}' cannot be negative.")

        for topic_name, topic in npc.topics.items():
            for req_item in topic.required_items:
                if req_item not in world.items:
                    errors.append(
                        f"NPC '{npc_key}' topic '{topic_name}' requires unknown item '{req_item}'."
                    )

    # Validate initial state
    init = world.initial_state
    if init.room not in world.rooms:
        errors.append(f"initial_state.room '{init.room}' does not exist in world.rooms.")
    if not (world.rules.min_health < init.health <= world.rules.max_health):
        errors.append(
            f"initial_state.health ({init.health}) must be in ({world.rules.min_health}, {world.rules.max_health}]."
        )
    if len(init.inventory) > world.rules.inventory_capacity:
        errors.append(
            f"initial_state.inventory exceeds inventory_capacity ({world.rules.inventory_capacity})."
        )
    for item_id in init.inventory:
        if item_id not in world.items:
            errors.append(f"initial_state.inventory references unknown item '{item_id}'.")

    # Validate win/lose conditions
    for wc in world.win_conditions:
        if wc.room is not None and wc.room not in world.rooms:
            errors.append(f"Win condition '{wc.id}' references unknown room '{wc.room}'.")
        for req_item in wc.required_items:
            if req_item not in world.items:
                errors.append(f"Win condition '{wc.id}' requires unknown item '{req_item}'.")

    for lc in world.lose_conditions:
        if lc.room is not None and lc.room not in world.rooms:
            errors.append(f"Lose condition '{lc.id}' references unknown room '{lc.room}'.")

    if errors:
        raise WorldValidationError("World configuration failed validation:\n- " + "\n- ".join(errors))

    # Finally verify initial state passes all invariants (including exact item conservation!)
    try:
        initial_state = initial_state_from_world(world)
        InvariantChecker.verify(initial_state, world)
    except Exception as exc:
        raise WorldValidationError(f"Initial world state violates invariants: {exc}") from exc
