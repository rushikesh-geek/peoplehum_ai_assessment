"""Deterministic NPC dialogue and merchant trading execution."""

from __future__ import annotations

from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from typing import Any

from app.domain.actions import (
    ActionExecutionResult,
    ActionType,
    TalkAction,
    TradeAction,
    TradeOperation,
    action_args_dict,
)
from app.domain.models import WorldDefinition
from app.domain.state import GameState
from app.engine.rules import evaluate_terminal_state, flags_match


def execute_talk(
    state: GameState,
    world: WorldDefinition,
    action: TalkAction,
) -> tuple[ActionExecutionResult, str | None]:
    """Validate NPC presence and topic, applying any authorized dialogue flags."""
    npc_id = action.npc
    args = action_args_dict(action)

    if npc_id not in world.npcs:
        return (
            ActionExecutionResult(
                type=ActionType.TALK,
                args=args,
                valid=False,
                reason="unknown_npc",
                message=f"There is nobody named '{npc_id}' in this world.",
            ),
            None,
        )

    npc = world.npcs[npc_id]
    if npc.room != state.room:
        return (
            ActionExecutionResult(
                type=ActionType.TALK,
                args=args,
                valid=False,
                reason="npc_not_in_room",
                message=f"{npc.name} is not here.",
            ),
            None,
        )

    changes: dict[str, Any] = {}
    events: list[str] = [f"talked:{npc_id}"]

    if action.topic is None:
        stock_desc = ""
        if npc.is_merchant:
            stock_items = state.npc_stock.get(npc_id, [])
            if stock_items:
                formatted = ", ".join(
                    f"{world.items[i].name} ({state.npc_prices[npc_id][i]} coins)"
                    for i in stock_items
                )
                stock_desc = f" For sale: {formatted}."
            else:
                stock_desc = " Stock is currently sold out."
        return (
            ActionExecutionResult(
                type=ActionType.TALK,
                args=args,
                valid=True,
                reason="ok",
                message=f"{npc.greeting}{stock_desc}",
                events=events,
            ),
            None,
        )

    topic_norm = action.topic.strip().lower()
    matched_key: str | None = None
    for t_key, t_def in npc.topics.items():
        if t_key.lower() == topic_norm or any(a.lower() == topic_norm for a in t_def.aliases):
            matched_key = t_key
            break

    if matched_key is None:
        return (
            ActionExecutionResult(
                type=ActionType.TALK,
                args=args,
                valid=False,
                reason="unknown_topic",
                message=f"{npc.name} has nothing particular to say about '{action.topic}'.",
            ),
            None,
        )

    topic_def = npc.topics[matched_key]
    if not flags_match(state, topic_def.required_flags) or any(
        req not in state.inventory for req in topic_def.required_items
    ):
        return (
            ActionExecutionResult(
                type=ActionType.TALK,
                args=args,
                valid=False,
                reason="topic_locked",
                message=f"{npc.name} will not discuss that right now.",
            ),
            None,
        )

    if topic_def.set_flags:
        flag_changes: dict[str, Any] = changes.setdefault("flags", {})
        for fk, fv in topic_def.set_flags.items():
            state.flags[fk] = fv
            flag_changes[fk] = fv
            events.append(f"flag:{fk}={fv}")

    new_status, terminal_narration = evaluate_terminal_state(state, world)
    if new_status != "playing":
        changes["status"] = {"from": "playing", "to": new_status}
        events.append(f"status:{new_status}")

    return (
        ActionExecutionResult(
            type=ActionType.TALK,
            args=args,
            valid=True,
            reason="ok",
            message=topic_def.response,
            state_changes=changes,
            events=events,
        ),
        terminal_narration,
    )


def execute_trade(
    state: GameState,
    world: WorldDefinition,
    action: TradeAction,
) -> tuple[ActionExecutionResult, str | None]:
    """Validate merchant presence, stock, ownership, affordability, capacity, and conservation."""
    npc_id = action.npc
    item_id = action.item
    args = action_args_dict(action)

    if npc_id not in world.npcs:
        return (
            ActionExecutionResult(
                type=ActionType.TRADE,
                args=args,
                valid=False,
                reason="unknown_npc",
                message=f"There is nobody named '{npc_id}' in this world.",
            ),
            None,
        )

    npc = world.npcs[npc_id]
    if npc.room != state.room:
        return (
            ActionExecutionResult(
                type=ActionType.TRADE,
                args=args,
                valid=False,
                reason="npc_not_in_room",
                message=f"{npc.name} is not here to trade.",
            ),
            None,
        )

    if not npc.is_merchant:
        return (
            ActionExecutionResult(
                type=ActionType.TRADE,
                args=args,
                valid=False,
                reason="npc_not_merchant",
                message=f"{npc.name} is not a merchant.",
            ),
            None,
        )

    if item_id not in world.items:
        return (
            ActionExecutionResult(
                type=ActionType.TRADE,
                args=args,
                valid=False,
                reason="unknown_item",
                message=f"There is no item called '{item_id}'.",
            ),
            None,
        )

    item_def = world.items[item_id]

    if action.operation == TradeOperation.BUY:
        stock = state.npc_stock[npc_id]
        if item_id not in stock:
            return (
                ActionExecutionResult(
                    type=ActionType.TRADE,
                    args=args,
                    valid=False,
                    reason="out_of_stock",
                    message=f"{npc.name} does not have the {item_def.name} in stock.",
                ),
                None,
            )
        if item_id in state.inventory:
            return (
                ActionExecutionResult(
                    type=ActionType.TRADE,
                    args=args,
                    valid=False,
                    reason="already_in_inventory",
                    message=f"You already carry the {item_def.name}.",
                ),
                None,
            )
        if len(state.inventory) >= world.rules.inventory_capacity:
            return (
                ActionExecutionResult(
                    type=ActionType.TRADE,
                    args=args,
                    valid=False,
                    reason="inventory_full",
                    message=f"Your pack is full ({len(state.inventory)}/{world.rules.inventory_capacity}).",
                ),
                None,
            )

        price = state.npc_prices[npc_id][item_id]
        if state.coins < price:
            return (
                ActionExecutionResult(
                    type=ActionType.TRADE,
                    args=args,
                    valid=False,
                    reason="insufficient_coins",
                    message=f"The {item_def.name} costs {price} coins, but you only have {state.coins}.",
                ),
                None,
            )

        old_coins = state.coins
        state.coins -= price
        stock.remove(item_id)
        state.inventory.append(item_id)
        new_status, terminal_narration = evaluate_terminal_state(state, world)
        return (
            ActionExecutionResult(
                type=ActionType.TRADE,
                args=args,
                valid=True,
                reason="ok",
                message=f"You buy the {item_def.name} from {npc.name} for {price} coins.",
                state_changes={
                    "coins": {"from": old_coins, "to": state.coins},
                    "inventory_added": item_id,
                },
                events=[f"bought:{item_id}:{price}"],
            ),
            terminal_narration,
        )

    # Operation == SELL
    if not npc.buys_items:
        return (
            ActionExecutionResult(
                type=ActionType.TRADE,
                args=args,
                valid=False,
                reason="merchant_does_not_buy",
                message=f"{npc.name} is not buying items.",
            ),
            None,
        )

    if item_id not in state.inventory:
        return (
            ActionExecutionResult(
                type=ActionType.TRADE,
                args=args,
                valid=False,
                reason="item_not_in_inventory",
                message=f"You do not carry the {item_def.name} to sell.",
            ),
            None,
        )

    if npc.buy_prices:
        if item_id not in npc.buy_prices:
            return (
                ActionExecutionResult(
                    type=ActionType.TRADE,
                    args=args,
                    valid=False,
                    reason="merchant_refuses_item",
                    message=f"{npc.name} has no interest in buying the {item_def.name}.",
                ),
                None,
            )
        sell_price = npc.buy_prices[item_id]
    else:
        raw_dec = Decimal(str(item_def.value)) * Decimal(str(world.rules.default_sell_price_ratio))
        rounding_mode = (
            ROUND_HALF_UP if world.rules.sell_price_rounding == "half_up" else ROUND_FLOOR
        )
        sell_price = int(raw_dec.quantize(Decimal("1"), rounding=rounding_mode))
        if sell_price <= 0:
            return (
                ActionExecutionResult(
                    type=ActionType.TRADE,
                    args=args,
                    valid=False,
                    reason="merchant_refuses_item",
                    message=f"{npc.name} offers nothing for the {item_def.name}.",
                ),
                None,
            )

    old_coins = state.coins
    state.coins += sell_price
    state.inventory.remove(item_id)
    state.npc_stock[npc_id].append(item_id)
    if item_id not in state.npc_prices[npc_id]:
        state.npc_prices[npc_id][item_id] = max(item_def.value, sell_price)

    new_status, terminal_narration = evaluate_terminal_state(state, world)
    return (
        ActionExecutionResult(
            type=ActionType.TRADE,
            args=args,
            valid=True,
            reason="ok",
            message=f"You sell the {item_def.name} to {npc.name} for {sell_price} coins.",
            state_changes={
                "coins": {"from": old_coins, "to": state.coins},
                "inventory_removed": item_id,
            },
            events=[f"sold:{item_id}:{sell_price}"],
        ),
        terminal_narration,
    )
