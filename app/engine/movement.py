"""Deterministic movement, lock validation, and room entry effect execution."""

from __future__ import annotations

from typing import Any

from app.domain.actions import ActionExecutionResult, ActionType, MoveAction, action_args_dict
from app.domain.invariants import door_identifier
from app.domain.models import WorldDefinition
from app.domain.state import GameState
from app.engine.rules import (
    apply_health_delta,
    evaluate_terminal_state,
    normalize_direction,
    unlock_exit_door,
)


def execute_move(
    state: GameState,
    world: WorldDefinition,
    action: MoveAction,
) -> tuple[ActionExecutionResult, str | None]:
    """Validate and execute a single movement action."""
    current_room = world.rooms[state.room]
    direction = normalize_direction(action.direction, current_room.exits)
    args = {"direction": direction}

    if direction not in current_room.exits:
        return (
            ActionExecutionResult(
                type=ActionType.MOVE,
                args=args,
                valid=False,
                reason="no_such_exit",
                message=f"There is no exit leading '{direction}' from {current_room.name}.",
            ),
            None,
        )

    exit_def = current_room.exits[direction]
    changes: dict[str, Any] = {}
    events: list[str] = []

    if exit_def.required_flag and not bool(state.flags.get(exit_def.required_flag)):
        return (
            ActionExecutionResult(
                type=ActionType.MOVE,
                args=args,
                valid=False,
                reason="missing_prerequisite",
                message=exit_def.blocked_message,
            ),
            None,
        )

    d_id = door_identifier(current_room.id, direction, exit_def)
    is_unlocked = (
        not exit_def.locked
        or d_id in state.unlocked_doors
        or (exit_def.unlock_flag is not None and bool(state.flags.get(exit_def.unlock_flag)))
    )

    if not is_unlocked:
        unlock_mode = exit_def.unlock_mode or world.rules.default_unlock_mode
        has_key = exit_def.key_item is not None and exit_def.key_item in state.inventory
        if unlock_mode in {"auto_with_key", "either"} and has_key and exit_def.key_item:
            newly_unlocked = unlock_exit_door(state, world, current_room.id, direction, exit_def)
            for unlocked_id in newly_unlocked:
                events.append(f"unlocked:{unlocked_id}")
            changes["unlocked_door"] = d_id
            if world.rules.consumes_key_on_unlock and world.items[exit_def.key_item].consumable:
                state.inventory.remove(exit_def.key_item)
                state.consumed_items.append(exit_def.key_item)
                events.append(f"consumed:{exit_def.key_item}")
        else:
            return (
                ActionExecutionResult(
                    type=ActionType.MOVE,
                    args=args,
                    valid=False,
                    reason="exit_locked",
                    message=exit_def.blocked_message,
                ),
                None,
            )

    old_room_id = state.room
    new_room_id = exit_def.target_room
    state.room = new_room_id
    changes["room"] = {"from": old_room_id, "to": new_room_id}
    events.append(f"moved:{old_room_id}->{new_room_id}")

    dest_room = world.rooms[new_room_id]
    effect_messages: list[str] = []
    for effect in dest_room.effects:
        if effect.trigger != "on_enter":
            continue
        if effect.once and effect.id in state.triggered_effects:
            continue
        if effect.required_flag and not bool(state.flags.get(effect.required_flag)):
            continue
        if effect.unless_flag and bool(state.flags.get(effect.unless_flag)):
            continue
        if effect.unless_item and effect.unless_item in state.inventory:
            continue

        if effect.once:
            state.triggered_effects.append(effect.id)

        if effect.health_delta != 0:
            before_h, after_h, actual_d = apply_health_delta(state, world, effect.health_delta)
            if actual_d != 0:
                changes["health"] = {"from": before_h, "to": after_h}
            events.append(f"health_delta:{actual_d}")

        if effect.set_flags:
            flag_changes: dict[str, Any] = changes.setdefault("flags", {})
            for fk, fv in effect.set_flags.items():
                state.flags[fk] = fv
                flag_changes[fk] = fv

        events.append(f"room_effect:{effect.id}")
        effect_messages.append(effect.message)

    new_status, terminal_narration = evaluate_terminal_state(state, world)
    if new_status != "playing":
        changes["status"] = {"from": "playing", "to": new_status}
        events.append(f"status:{new_status}")

    msg = f"You move {direction} to {dest_room.name}."
    if effect_messages:
        msg = f"{msg} {' '.join(effect_messages)}"

    return (
        ActionExecutionResult(
            type=ActionType.MOVE,
            args=action_args_dict(MoveAction(direction=direction)),
            valid=True,
            reason="ok",
            message=msg,
            state_changes=changes,
            events=events,
        ),
        terminal_narration,
    )
