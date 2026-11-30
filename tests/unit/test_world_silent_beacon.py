"""Exhaustive tests verifying LANTERN - The Silent Beacon world and hardened engine rules."""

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
def beacon_world(project_root: Path):
    return load_world_from_file(project_root / "world.yaml", allow_non_authoritative=False)


@pytest.fixture
def engine() -> GameEngine:
    return GameEngine()


def test_silent_beacon_exact_entity_counts(beacon_world) -> None:
    assert len(beacon_world.rooms) == 8
    assert len(beacon_world.items) == 12
    assert len(beacon_world.npcs) == 1
    locked_doors = {
        ex.door_id
        for r in beacon_world.rooms.values()
        for ex in r.exits.values()
        if ex.locked
    }
    keys = {
        ex.key_item
        for r in beacon_world.rooms.values()
        for ex in r.exits.values()
        if ex.locked
    }
    assert locked_doors == {"iron_grate", "brass_hatch"}
    assert keys == {"iron_gate_key", "brass_hatch_key"}


def test_movement_no_room_id_bypass_and_wrong_key_rejected(beacon_world, engine: GameEngine) -> None:
    state = initial_state_from_world(beacon_world)

    # Cannot bypass exits by passing room ID as direction
    bypass = engine.execute_actions(state, beacon_world, [MoveAction(direction="beacon_crown")])
    assert bypass.results[0].valid is False
    assert bypass.results[0].reason == "no_such_exit"
    assert bypass.new_state.room == "harbor_gate"

    # Carrying wrong key (brass_hatch_key) cannot unlock iron_grate
    wrong_key_state = state.isolated_copy()
    wrong_key_state.room_items["gear_loft"].remove("brass_hatch_key")
    wrong_key_state.inventory.append("brass_hatch_key")

    blocked = engine.execute_actions(wrong_key_state, beacon_world, [MoveAction(direction="north")])
    assert blocked.results[0].valid is False
    assert blocked.results[0].reason == "exit_locked"

    use_wrong_loc = engine.execute_actions(
        wrong_key_state,
        beacon_world,
        [UseAction(item="brass_hatch_key", target="north")],
    )
    assert use_wrong_loc.results[0].valid is False
    assert use_wrong_loc.results[0].reason == "wrong_location"


def test_use_key_rejects_invalid_target_instead_of_ignoring_it(beacon_world, engine: GameEngine) -> None:
    state = initial_state_from_world(beacon_world)
    state.room_items["boathouse"].remove("iron_gate_key")
    state.inventory.append("iron_gate_key")

    # Bogus target must fail with invalid_target, NOT unlock north gate!
    bad_target = engine.execute_actions(
        state,
        beacon_world,
        [UseAction(item="iron_gate_key", target="harbor_bell")],
    )
    assert bad_target.results[0].valid is False
    assert bad_target.results[0].reason == "invalid_target"
    assert "door:iron_grate" not in bad_target.new_state.unlocked_doors

    # Valid direction target succeeds
    good_target = engine.execute_actions(
        bad_target.new_state,
        beacon_world,
        [UseAction(item="iron_gate_key", target="north")],
    )
    assert good_target.results[0].valid is True
    assert "door:iron_grate" in good_target.new_state.unlocked_doors


def test_sell_price_rounding_floor_and_half_up(beacon_world, engine: GameEngine) -> None:
    # prism_lens has value=5, default_sell_price_ratio=0.5 -> 2.5
    # With world.yaml rounding="floor", sell price must be 2
    state = initial_state_from_world(beacon_world)
    state.room = "salt_market"
    state.room_items["archive_hall"].remove("prism_lens")
    state.inventory.append("prism_lens")

    sold_floor = engine.execute_actions(
        state,
        beacon_world,
        [TradeAction(npc="maren", operation=TradeOperation.SELL, item="prism_lens")],
    )
    assert sold_floor.results[0].valid is True
    assert sold_floor.new_state.coins == 7  # 5 + floor(2.5) = 7
    InvariantChecker.verify(sold_floor.new_state, beacon_world)

    # With rounding="half_up", sell price must be 3
    half_up_world = beacon_world.model_copy(deep=True)
    half_up_world.rules.sell_price_rounding = "half_up"
    sold_half_up = engine.execute_actions(
        state,
        half_up_world,
        [TradeAction(npc="maren", operation=TradeOperation.SELL, item="prism_lens")],
    )
    assert sold_half_up.results[0].valid is True
    assert sold_half_up.new_state.coins == 8  # 5 + round_half_up(2.5) = 8


def test_three_action_sequence_stops_on_second_failure(beacon_world, engine: GameEngine) -> None:
    state = initial_state_from_world(beacon_world)
    res = engine.execute_actions(
        state,
        beacon_world,
        [
            TakeAction(item="driftwood_ledger"),
            MoveAction(direction="north"),  # Locked iron_grate -> MUST FAIL
            MoveAction(direction="east"),   # MUST NEVER EXECUTE
        ],
    )
    assert res.halted_on_invalid is True
    assert len(res.results) == 2
    assert res.results[0].valid is True
    assert res.results[1].valid is False
    assert res.results[1].reason == "exit_locked"
    assert res.new_state.inventory == ["driftwood_ledger"]
    assert res.new_state.room == "harbor_gate"


def test_hazard_healing_death_and_terminal_freeze(beacon_world, engine: GameEngine) -> None:
    state = initial_state_from_world(beacon_world)
    # Enter tide_steps without oilskin_coat: 10 -> 7
    s1 = engine.execute_actions(state, beacon_world, [MoveAction(direction="south")]).new_state
    assert s1.health == 7

    # Eat sea_salt_biscuit (+2 => 9, consumed)
    s2 = engine.execute_actions(
        s1,
        beacon_world,
        [
            MoveAction(direction="north"),
            MoveAction(direction="east"),
            TakeAction(item="sea_salt_biscuit"),
            UseAction(item="sea_salt_biscuit"),
            MoveAction(direction="west"),
        ],
    )
    assert all(r.valid for r in s2.results)
    assert s2.new_state.health == 9
    assert "sea_salt_biscuit" in s2.new_state.consumed_items

    # Repeated freezing surf drops health 9 -> 6 -> 3 -> 0 (lost)
    cur = s2.new_state
    for _ in range(3):
        cur = engine.execute_actions(cur, beacon_world, [MoveAction(direction="south")]).new_state
        if cur.status == "playing":
            cur = engine.execute_actions(cur, beacon_world, [MoveAction(direction="north")]).new_state
    assert cur.health == 0
    assert cur.status == "lost"

    after = engine.execute_actions(
        cur,
        beacon_world,
        [TakeAction(item="tarnished_compass"), MoveAction(direction="north")],
    )
    assert after.already_terminal is True
    assert after.results == []
    assert after.state_changed is False


def test_prerequisite_guard_on_ember_flask_and_full_win_walkthrough(
    beacon_world, engine: GameEngine
) -> None:
    state = initial_state_from_world(beacon_world)

    # Full playthrough exercising both locked doors, shopkeeper trade, capacity drop, and beacon sequence
    actions = [
        TakeAction(item="harbor_bell"),  # Invalid non-portable check? Wait - run separately below so sequence doesn't halt!
    ]
    bad_bell = engine.execute_actions(state, beacon_world, actions)
    assert bad_bell.results[0].valid is False
    assert bad_bell.results[0].reason == "item_not_portable"

    # Using ember_flask in beacon_crown BEFORE fitting lens or winding clockwork fails cleanly
    premature = state.isolated_copy()
    premature.room = "beacon_crown"
    premature.npc_stock["maren"].remove("ember_flask")
    premature.inventory.append("ember_flask")
    premature_out = engine.execute_actions(premature, beacon_world, [UseAction(item="ember_flask")])
    assert premature_out.results[0].valid is False
    assert premature_out.results[0].reason == "missing_prerequisite"
    assert "ember_flask" in premature_out.new_state.inventory

    full_run = engine.execute_actions(
        state,
        beacon_world,
        [
            TakeAction(item="tarnished_compass"),
            MoveAction(direction="east"),
            TalkAction(npc="maren", topic="tide"),
            TradeAction(npc="maren", operation=TradeOperation.SELL, item="tarnished_compass"),  # 5+2=7
            TradeAction(npc="maren", operation=TradeOperation.BUY, item="oilskin_coat"),       # 7-3=4
            MoveAction(direction="west"),
            MoveAction(direction="south"),  # tide_steps protected by coat -> 10 HP
            MoveAction(direction="east"),
            TakeAction(item="iron_gate_key"),
            TakeAction(item="silver_locket"),
            MoveAction(direction="west"),
            MoveAction(direction="north"),
            MoveAction(direction="east"),
            TradeAction(npc="maren", operation=TradeOperation.SELL, item="silver_locket"),      # 4+3=7
            TradeAction(npc="maren", operation=TradeOperation.BUY, item="ember_flask"),         # 7-4=3
            MoveAction(direction="west"),
            UseAction(item="iron_gate_key"),
            MoveAction(direction="north"),
            TakeAction(item="prism_lens"),
            TakeAction(item="winding_crank"),
            MoveAction(direction="up"),
            UseAction(item="winding_crank"),
            DropAction(item="iron_gate_key"),  # free a slot from 5/5 to 4/5
            TakeAction(item="brass_hatch_key"),
            UseAction(item="brass_hatch_key"),
            MoveAction(direction="up"),
            MoveAction(direction="up"),
            UseAction(item="prism_lens"),
            UseAction(item="ember_flask"),
            InventoryAction(),  # halted cleanly after winning
        ],
    )
    assert full_run.new_state.status == "won"
    assert full_run.new_state.room == "beacon_crown"
    assert full_run.new_state.health == 10
    assert full_run.new_state.coins == 3
    assert full_run.new_state.flags.get("beacon_lit") is True
    assert len(full_run.results) == 29  # 30th trailing InventoryAction skipped
    InvariantChecker.verify(full_run.new_state, beacon_world)
