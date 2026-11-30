"""Exhaustive unit tests for the deterministic GameEngine."""

from __future__ import annotations

from pathlib import Path
import pytest

from app.domain.actions import (
    DropAction,
    InventoryAction,
    LookAction,
    MoveAction,
    TakeAction,
    TalkAction,
    TradeAction,
    TradeOperation,
    UseAction,
)
from app.domain.invariants import InvariantChecker
from app.domain.state import initial_state_from_world
from app.engine.executor import GameEngine
from app.world.loader import load_world_from_file


@pytest.fixture
def world(fixtures_dir: Path):
    return load_world_from_file(
        fixtures_dir / "dev_non_authoritative_world.yaml",
        allow_non_authoritative=True,
    )


@pytest.fixture
def engine() -> GameEngine:
    return GameEngine()


def test_valid_and_invalid_movement(world, engine: GameEngine) -> None:
    state = initial_state_from_world(world)

    ok_move = engine.execute_actions(state, world, [MoveAction(direction="e")])
    assert ok_move.results[0].valid is True
    assert ok_move.new_state.room == "alcove"

    bad_move = engine.execute_actions(ok_move.new_state, world, [MoveAction(direction="north")])
    assert bad_move.results[0].valid is False
    assert bad_move.results[0].reason == "no_such_exit"
    assert bad_move.new_state.room == "alcove"


def test_locked_exit_requires_key_and_unlocks_bidirectionally(world, engine: GameEngine) -> None:
    state = initial_state_from_world(world)

    blocked = engine.execute_actions(state, world, [MoveAction(direction="west")])
    assert blocked.results[0].valid is False
    assert blocked.results[0].reason == "exit_locked"
    assert blocked.new_state.room == "courtyard"

    # With brass_key, explicit use unlocks gate and allows passing even without key later
    state_with_key = state.isolated_copy()
    state_with_key.room_items["cellar"].remove("brass_key")
    state_with_key.inventory.append("brass_key")

    unlocked = engine.execute_actions(
        state_with_key,
        world,
        [UseAction(item="brass_key"), MoveAction(direction="west")],
    )
    assert [r.valid for r in unlocked.results] == [True, True]
    assert unlocked.new_state.room == "tower_landing"
    assert unlocked.new_state.flags.get("gate_unlocked") is True

    # Dropping key inside tower_landing still allows returning through unlocked door
    back = engine.execute_actions(
        unlocked.new_state,
        world,
        [DropAction(item="brass_key"), MoveAction(direction="east")],
    )
    assert [r.valid for r in back.results] == [True, True]
    assert back.new_state.room == "courtyard"


def test_strict_on_use_unlock_mode_blocks_auto_move(world, engine: GameEngine) -> None:
    strict_world = world.model_copy(deep=True)
    strict_world.rooms["courtyard"].exits["west"].unlock_mode = "on_use"

    state = initial_state_from_world(strict_world)
    state.room_items["cellar"].remove("brass_key")
    state.inventory.append("brass_key")

    blocked = engine.execute_actions(state, strict_world, [MoveAction(direction="west")])
    assert blocked.results[0].valid is False
    assert blocked.results[0].reason == "exit_locked"


def test_portability_and_inventory_capacity_and_conservation(world, engine: GameEngine) -> None:
    state = initial_state_from_world(world)

    # Non-portable sundial rejected
    fixed = engine.execute_actions(state, world, [TakeAction(item="stone_sundial")])
    assert fixed.results[0].valid is False
    assert fixed.results[0].reason == "item_not_portable"

    # Fill inventory to capacity (5)
    # 3 from courtyard + 1 from alcove + 1 from cellar (with cloak or direct)
    s1 = engine.execute_actions(
        state,
        world,
        [
            TakeAction(item="rusty_coin_pouch"),
            TakeAction(item="chalk_stick"),
            TakeAction(item="torn_note"),
            MoveAction(direction="east"),
            TakeAction(item="copper_compass"),
            TradeAction(npc="tomas", operation=TradeOperation.BUY, item="wool_cloak"),
        ],
    )
    assert len(s1.new_state.inventory) == 5
    assert all(r.valid for r in s1.results)

    # Attempting to buy 6th item fails with inventory_full
    sixth = engine.execute_actions(
        s1.new_state,
        world,
        [TradeAction(npc="tomas", operation=TradeOperation.BUY, item="herbal_tonic")],
    )
    assert sixth.results[0].valid is False
    assert sixth.results[0].reason == "inventory_full"
    assert sixth.new_state.coins == s1.new_state.coins

    # Drop an item then take failsafe verification
    dropped = engine.execute_actions(
        s1.new_state,
        world,
        [DropAction(item="chalk_stick")],
    )
    assert dropped.results[0].valid is True
    assert "chalk_stick" in dropped.new_state.room_items["alcove"]
    InvariantChecker.verify(dropped.new_state, world)


def test_trading_buy_sell_affordability_and_npc_presence(world, engine: GameEngine) -> None:
    state = initial_state_from_world(world)

    # NPC not in courtyard
    wrong_room = engine.execute_actions(
        state,
        world,
        [TradeAction(npc="tomas", operation=TradeOperation.BUY, item="wool_cloak")],
    )
    assert wrong_room.results[0].valid is False
    assert wrong_room.results[0].reason == "npc_not_in_room"

    # Take token (sell=3), move to alcove, buy cloak (3) + flint (3) -> insufficient coins before sell!
    # Start coins = 5. Buy cloak (-3 => 2), try buy flint (3) => insufficient_coins!
    outcome = engine.execute_actions(
        state,
        world,
        [
            TakeAction(item="rusty_coin_pouch"),
            MoveAction(direction="east"),
            TradeAction(npc="tomas", operation=TradeOperation.BUY, item="wool_cloak"),
            TradeAction(npc="tomas", operation=TradeOperation.BUY, item="signal_flint"),
        ],
    )
    assert [r.valid for r in outcome.results] == [True, True, True, False]
    assert outcome.results[-1].reason == "insufficient_coins"
    assert outcome.new_state.coins == 2
    assert "wool_cloak" in outcome.new_state.inventory
    assert "signal_flint" in outcome.new_state.npc_stock["tomas"]

    # Sell token (+3 => 5 coins), then buy signal_flint (-3 => 2 coins)
    sold_and_bought = engine.execute_actions(
        outcome.new_state,
        world,
        [
            TradeAction(npc="tomas", operation=TradeOperation.SELL, item="rusty_coin_pouch"),
            TradeAction(npc="tomas", operation=TradeOperation.BUY, item="signal_flint"),
        ],
    )
    assert [r.valid for r in sold_and_bought.results] == [True, True]
    assert sold_and_bought.new_state.coins == 2
    assert "signal_flint" in sold_and_bought.new_state.inventory
    assert "rusty_coin_pouch" in sold_and_bought.new_state.npc_stock["tomas"]
    InvariantChecker.verify(sold_and_bought.new_state, world)


def test_health_damage_healing_consumable_and_loss_condition(world, engine: GameEngine) -> None:
    state = initial_state_from_world(world)

    # Enter cellar WITHOUT wool_cloak -> -4 health (10 -> 6)
    first_dip = engine.execute_actions(state, world, [MoveAction(direction="north")])
    assert first_dip.new_state.health == 6
    assert first_dip.new_state.status == "playing"

    # Buy tonic (2 coins) and heal back to max 10 (6 + 5 clamped to 10), tonic consumed
    heal_run = engine.execute_actions(
        first_dip.new_state,
        world,
        [
            MoveAction(direction="south"),
            MoveAction(direction="east"),
            TradeAction(npc="tomas", operation=TradeOperation.BUY, item="herbal_tonic"),
            UseAction(item="herbal_tonic"),
        ],
    )
    assert all(r.valid for r in heal_run.results)
    assert heal_run.new_state.health == 10
    assert "herbal_tonic" not in heal_run.new_state.inventory
    assert "herbal_tonic" in heal_run.new_state.consumed_items
    InvariantChecker.verify(heal_run.new_state, world)

    # Repeatedly enter cellar without cloak: 10 -> 6 -> 2 -> 0 (clamped, status='lost')
    s = heal_run.new_state
    s = engine.execute_actions(s, world, [MoveAction(direction="west"), MoveAction(direction="north")]).new_state
    assert s.health == 6
    s = engine.execute_actions(s, world, [MoveAction(direction="south"), MoveAction(direction="north")]).new_state
    assert s.health == 2
    fatal = engine.execute_actions(
        s,
        world,
        [
            MoveAction(direction="south"),
            MoveAction(direction="north"),
            TakeAction(item="brass_key"),  # Must NOT execute after loss!
        ],
    )
    assert fatal.new_state.health == 0
    assert fatal.new_state.status == "lost"
    assert len(fatal.results) == 2  # 3rd action halted because game ended
    assert "brass_key" not in fatal.new_state.inventory

    # Further actions on lost state do nothing
    after_loss = engine.execute_actions(fatal.new_state, world, [LookAction()])
    assert after_loss.already_terminal is True
    assert after_loss.results == []
    assert after_loss.state_changed is False


def test_multi_action_stops_on_first_failure_preserving_prior_successes(world, engine: GameEngine) -> None:
    state = initial_state_from_world(world)
    outcome = engine.execute_actions(
        state,
        world,
        [
            TakeAction(item="torn_note"),
            MoveAction(direction="west"),  # Invalid: locked!
            MoveAction(direction="east"),  # Must NOT run!
        ],
    )
    assert outcome.halted_on_invalid is True
    assert len(outcome.results) == 2
    assert outcome.results[0].valid is True
    assert outcome.results[1].valid is False
    assert outcome.results[1].reason == "exit_locked"
    assert "torn_note" in outcome.new_state.inventory
    assert outcome.new_state.room == "courtyard"


def test_full_win_walkthrough_and_terminal_freeze(world, engine: GameEngine) -> None:
    state = initial_state_from_world(world)
    walkthrough = [
        MoveAction(direction="east"),
        TalkAction(npc="tomas", topic="cellar"),
        TradeAction(npc="tomas", operation=TradeOperation.BUY, item="wool_cloak"),
        MoveAction(direction="west"),
        MoveAction(direction="north"),  # Protected by wool_cloak => 10 health!
        TakeAction(item="brass_key"),
        MoveAction(direction="south"),
        MoveAction(direction="east"),
        DropAction(item="wool_cloak"),  # Free a slot if needed; still 5 -> 4
        TakeAction(item="copper_compass"),
        TradeAction(npc="tomas", operation=TradeOperation.SELL, item="copper_compass"),
        TradeAction(npc="tomas", operation=TradeOperation.BUY, item="signal_flint"),
        MoveAction(direction="west"),
        UseAction(item="brass_key"),
        MoveAction(direction="west"),
        MoveAction(direction="up"),
        UseAction(item="signal_flint"),
        InventoryAction(),  # Should NOT run after winning!
    ]
    outcome = engine.execute_actions(state, world, walkthrough)
    assert outcome.new_state.status == "won"
    assert outcome.new_state.room == "belfry"
    assert outcome.new_state.health == 10
    assert outcome.new_state.flags.get("beacon_lit") is True
    assert "signal_flint" in outcome.new_state.consumed_items
    assert len(outcome.results) == len(walkthrough) - 1  # halted before trailing InventoryAction
    InvariantChecker.verify(outcome.new_state, world)

    # Terminal state protection
    post_win = engine.execute_actions(outcome.new_state, world, [MoveAction(direction="down")])
    assert post_win.already_terminal is True
    assert post_win.results == []
    assert post_win.new_state.room == "belfry"
