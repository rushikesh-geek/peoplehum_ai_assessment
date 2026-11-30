"""Deterministic item usage validation and effect application."""

from __future__ import annotations

from typing import Any

from app.domain.actions import ActionExecutionResult, ActionType, UseAction, action_args_dict
from app.domain.invariants import door_identifier
from app.domain.models import ItemUseRuleDef, WorldDefinition
from app.domain.state import GameState
from app.engine.rules import (
    apply_health_delta,
    evaluate_terminal_state,
    flags_match,
    unlock_exit_door,
)


def _select_use_rule(
    rules: list[ItemUseRuleDef],
    target: str | None,
) -> tuple[ItemUseRuleDef | None, str | None]:
    if not rules:
        return None, "item_not_usable"

    if target is None:
        generic = [r for r in rules if r.target is None]
        if generic:
            return generic[0], None
        if len(rules) == 1:
            return rules[0], None
        return None, "missing_target"

    exact = [r for r in rules if r.target == target]
    if exact:
        return exact[0], None

    unlock_rules = [r for r in rules if r.unlocks_matching_locked_exit or r.unlocks_exit]
    if unlock_rules:
        return unlock_rules[0], None

    return None, "invalid_target"


def execute_use(
    state: GameState,
    world: WorldDefinition,
    action: UseAction,
) -> tuple[ActionExecutionResult, str | None]:
    """Validate ownership, target, location, flags, and execute item effects."""
    item_id = action.item
    args = action_args_dict(action)

    if item_id not in world.items:
        return (
            ActionExecutionResult(
                type=ActionType.USE,
                args=args,
                valid=False,
                reason="unknown_item",
                message=f"There is no item called '{item_id}' in this world.",
            ),
            None,
        )

    if item_id not in state.inventory:
        return (
            ActionExecutionResult(
                type=ActionType.USE,
                args=args,
                valid=False,
                reason="item_not_in_inventory",
                message=f"You do not carry the {world.items[item_id].name}.",
            ),
            None,
        )

    item_def = world.items[item_id]
    rule, select_err = _select_use_rule(item_def.use_rules, action.target)
    if rule is None:
        return (
            ActionExecutionResult(
                type=ActionType.USE,
                args=args,
                valid=False,
                reason=select_err or "item_not_usable",
                message=f"You cannot use the {item_def.name} like that.",
            ),
            None,
        )

    if rule.allowed_rooms is not None and state.room not in rule.allowed_rooms:
        return (
            ActionExecutionResult(
                type=ActionType.USE,
                args=args,
                valid=False,
                reason="wrong_location",
                message=f"The {item_def.name} has no effect here in {world.rooms[state.room].name}.",
            ),
            None,
        )

    if rule.already_used_flag and bool(state.flags.get(rule.already_used_flag)):
        return (
            ActionExecutionResult(
                type=ActionType.USE,
                args=args,
                valid=False,
                reason="already_used",
                message=rule.already_used_message or f"The {item_def.name} has already been used for that.",
            ),
            None,
        )

    if not flags_match(state, rule.required_flags):
        return (
            ActionExecutionResult(
                type=ActionType.USE,
                args=args,
                valid=False,
                reason="missing_prerequisite",
                message=f"Conditions are not yet right to use the {item_def.name}.",
            ),
            None,
        )

    if any(req not in state.inventory for req in rule.required_items):
        return (
            ActionExecutionResult(
                type=ActionType.USE,
                args=args,
                valid=False,
                reason="missing_required_item",
                message=f"You are missing something needed alongside the {item_def.name}.",
            ),
            None,
        )

    changes: dict[str, Any] = {}
    events: list[str] = [f"used:{item_id}"]

    # Handle exit unlocking if specified
    if rule.unlocks_exit is not None:
        u_room = rule.unlocks_exit["room"]
        u_dir = rule.unlocks_exit["direction"]
        if state.room != u_room:
            return (
                ActionExecutionResult(
                    type=ActionType.USE,
                    args=args,
                    valid=False,
                    reason="wrong_location",
                    message=f"There is nothing here to unlock with the {item_def.name}.",
                ),
                None,
            )
        exit_def = world.rooms[u_room].exits[u_dir]
        d_id = door_identifier(u_room, u_dir, exit_def)
        if not exit_def.locked or d_id in state.unlocked_doors:
            return (
                ActionExecutionResult(
                    type=ActionType.USE,
                    args=args,
                    valid=False,
                    reason="already_unlocked",
                    message="That passage is already unlocked.",
                ),
                None,
            )
        unlocked = unlock_exit_door(state, world, u_room, u_dir, exit_def)
        changes["unlocked_door"] = d_id
        for uid in unlocked:
            events.append(f"unlocked:{uid}")

    elif rule.unlocks_matching_locked_exit:
        room = world.rooms[state.room]
        matching_exits = [
            (d, ex)
            for d, ex in room.exits.items()
            if ex.locked and ex.key_item == item_id
        ]
        if action.target is not None:
            t_norm = action.target.strip().lower().replace(" ", "_")
            generic_door_words = {"door", "gate", "hatch", "lock", "keyhole"}
            named_exits = [
                (d, ex)
                for d, ex in room.exits.items()
                if d.lower() == t_norm or (ex.door_id and ex.door_id.lower() == t_norm)
            ]
            if named_exits:
                matching_exits = [
                    (d, ex)
                    for d, ex in matching_exits
                    if d.lower() == t_norm or (ex.door_id and ex.door_id.lower() == t_norm)
                ]
            elif t_norm not in generic_door_words:
                return (
                    ActionExecutionResult(
                        type=ActionType.USE,
                        args=args,
                        valid=False,
                        reason="invalid_target",
                        message=f"You cannot use the {item_def.name} on '{action.target}'.",
                    ),
                    None,
                )
        if not matching_exits:
            return (
                ActionExecutionResult(
                    type=ActionType.USE,
                    args=args,
                    valid=False,
                    reason="no_matching_locked_exit",
                    message=f"There is no matching locked door here for the {item_def.name}.",
                ),
                None,
            )
        unlocked_any = False
        for d, ex in matching_exits:
            newly_unlocked = unlock_exit_door(state, world, room.id, d, ex)
            if newly_unlocked:
                changes.setdefault("unlocked_doors", []).extend(newly_unlocked)
                for uid in newly_unlocked:
                    events.append(f"unlocked:{uid}")
                unlocked_any = True
        if not unlocked_any:
            return (
                ActionExecutionResult(
                    type=ActionType.USE,
                    args=args,
                    valid=False,
                    reason="already_unlocked",
                    message="The matching exit is already unlocked.",
                ),
                None,
            )

    # Health modification
    if rule.health_delta != 0:
        before_h, after_h, actual_d = apply_health_delta(state, world, rule.health_delta)
        if actual_d != 0:
            changes["health"] = {"from": before_h, "to": after_h}
        events.append(f"health_delta:{actual_d}")

    # Flag updates
    if rule.set_flags:
        flag_changes: dict[str, Any] = changes.setdefault("flags", {})
        for fk, fv in rule.set_flags.items():
            state.flags[fk] = fv
            flag_changes[fk] = fv
            events.append(f"flag:{fk}={fv}")

    # Consumable removal
    should_consume = rule.consumes_item if rule.consumes_item is not None else item_def.consumable
    if should_consume:
        state.inventory.remove(item_id)
        state.consumed_items.append(item_id)
        changes["consumed_item"] = item_id
        events.append(f"consumed:{item_id}")

    new_status, terminal_narration = evaluate_terminal_state(state, world)
    if new_status != "playing":
        changes["status"] = {"from": "playing", "to": new_status}
        events.append(f"status:{new_status}")

    return (
        ActionExecutionResult(
            type=ActionType.USE,
            args=args,
            valid=True,
            reason="ok",
            message=rule.message,
            state_changes=changes,
            events=events,
        ),
        terminal_narration,
    )
