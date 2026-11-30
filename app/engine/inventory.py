"""Deterministic take, drop, inventory, and look action handlers."""

from __future__ import annotations

from app.domain.actions import (
    ActionExecutionResult,
    ActionType,
    DropAction,
    InventoryAction,
    LookAction,
    TakeAction,
    action_args_dict,
)
from app.domain.models import WorldDefinition
from app.domain.state import GameState


def execute_take(
    state: GameState,
    world: WorldDefinition,
    action: TakeAction,
) -> ActionExecutionResult:
    """Validate item existence, room location, portability, and capacity."""
    item_id = action.item
    args = action_args_dict(action)

    if item_id not in world.items:
        return ActionExecutionResult(
            type=ActionType.TAKE,
            args=args,
            valid=False,
            reason="unknown_item",
            message=f"There is no item called '{item_id}' in this world.",
        )

    if item_id in state.inventory:
        return ActionExecutionResult(
            type=ActionType.TAKE,
            args=args,
            valid=False,
            reason="already_in_inventory",
            message=f"You are already carrying the {world.items[item_id].name}.",
        )

    room_items = state.room_items[state.room]
    if item_id not in room_items:
        return ActionExecutionResult(
            type=ActionType.TAKE,
            args=args,
            valid=False,
            reason="item_not_in_room",
            message=f"You do not see any {world.items[item_id].name} here.",
        )

    item_def = world.items[item_id]
    if not item_def.portable:
        return ActionExecutionResult(
            type=ActionType.TAKE,
            args=args,
            valid=False,
            reason="item_not_portable",
            message=f"The {item_def.name} cannot be taken; it is fixed in place.",
        )

    if len(state.inventory) >= world.rules.inventory_capacity:
        return ActionExecutionResult(
            type=ActionType.TAKE,
            args=args,
            valid=False,
            reason="inventory_full",
            message=f"Your pack is full ({len(state.inventory)}/{world.rules.inventory_capacity} items).",
        )

    room_items.remove(item_id)
    state.inventory.append(item_id)
    return ActionExecutionResult(
        type=ActionType.TAKE,
        args=args,
        valid=True,
        reason="ok",
        message=f"You take the {item_def.name}.",
        state_changes={"inventory_added": item_id, "room_removed": item_id},
        events=[f"took:{item_id}"],
    )


def execute_drop(
    state: GameState,
    world: WorldDefinition,
    action: DropAction,
) -> ActionExecutionResult:
    """Validate ownership and drop item into the current room."""
    item_id = action.item
    args = action_args_dict(action)

    if item_id not in world.items:
        return ActionExecutionResult(
            type=ActionType.DROP,
            args=args,
            valid=False,
            reason="unknown_item",
            message=f"There is no item called '{item_id}' in this world.",
        )

    if item_id not in state.inventory:
        return ActionExecutionResult(
            type=ActionType.DROP,
            args=args,
            valid=False,
            reason="item_not_in_inventory",
            message=f"You are not carrying any {world.items[item_id].name}.",
        )

    state.inventory.remove(item_id)
    state.room_items[state.room].append(item_id)
    return ActionExecutionResult(
        type=ActionType.DROP,
        args=args,
        valid=True,
        reason="ok",
        message=f"You drop the {world.items[item_id].name} in {world.rooms[state.room].name}.",
        state_changes={"inventory_removed": item_id, "room_added": item_id},
        events=[f"dropped:{item_id}"],
    )


def execute_inventory(
    state: GameState,
    world: WorldDefinition,
    action: InventoryAction,
) -> ActionExecutionResult:
    """Inspect current inventory contents and coin count."""
    cap = world.rules.inventory_capacity
    if not state.inventory:
        msg = f"Your pack is empty (0/{cap}). You carry {state.coins} coins."
    else:
        names = ", ".join(world.items[i].name for i in state.inventory)
        msg = f"Inventory ({len(state.inventory)}/{cap}): {names}. Coins: {state.coins}."
    return ActionExecutionResult(
        type=ActionType.INVENTORY,
        args=action_args_dict(action),
        valid=True,
        reason="ok",
        message=msg,
        events=["inspected_inventory"],
    )


def execute_look(
    state: GameState,
    world: WorldDefinition,
    action: LookAction,
) -> ActionExecutionResult:
    """Inspect the current room or a specific visible entity."""
    args = action_args_dict(action)
    room = world.rooms[state.room]

    if action.target is None:
        visible_items = [world.items[i].name for i in state.room_items[state.room]]
        visible_npcs = [world.npcs[n].name for n in room.npcs]
        exits = ", ".join(sorted(room.exits.keys())) or "none"
        parts = [f"{room.name}: {room.description.strip()}", f"Exits: {exits}."]
        if visible_items:
            parts.append(f"Visible items: {', '.join(visible_items)}.")
        if visible_npcs:
            parts.append(f"Present: {', '.join(visible_npcs)}.")
        return ActionExecutionResult(
            type=ActionType.LOOK,
            args=args,
            valid=True,
            reason="ok",
            message=" ".join(parts),
            events=[f"looked:{room.id}"],
        )

    target = action.target
    if target in state.inventory or target in state.room_items[state.room]:
        item_def = world.items[target]
        return ActionExecutionResult(
            type=ActionType.LOOK,
            args=args,
            valid=True,
            reason="ok",
            message=f"{item_def.name}: {item_def.description.strip()}",
            events=[f"looked_item:{target}"],
        )

    if target in room.npcs:
        npc_def = world.npcs[target]
        return ActionExecutionResult(
            type=ActionType.LOOK,
            args=args,
            valid=True,
            reason="ok",
            message=f"{npc_def.name}: {npc_def.description.strip()}",
            events=[f"looked_npc:{target}"],
        )

    if target in room.exits:
        exit_def = room.exits[target]
        desc = exit_def.description or f"Passage leading {target}."
        return ActionExecutionResult(
            type=ActionType.LOOK,
            args=args,
            valid=True,
            reason="ok",
            message=desc.strip(),
            events=[f"looked_exit:{target}"],
        )

    return ActionExecutionResult(
        type=ActionType.LOOK,
        args=args,
        valid=False,
        reason="target_not_visible",
        message=f"You do not see '{target}' here.",
    )
