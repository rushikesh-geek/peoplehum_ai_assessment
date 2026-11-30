"""Additional edge-case unit tests for talk, look, inventory, and item use rules."""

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


def test_look_and_inventory_targets(world, engine: GameEngine) -> None:
    state = initial_state_from_world(world)

    res = engine.execute_actions(
        state,
        world,
        [
            LookAction(),
            LookAction(target="stone_sundial"),
            LookAction(target="east"),
            InventoryAction(),
        ],
    )
    assert [r.valid for r in res.results] == [True, True, True, True]
    assert "Watchtower Courtyard" in res.results[0].message
    assert "limestone sundial" in res.results[1].message.lower()
    assert "0/5" in res.results[3].message

    missing = engine.execute_actions(state, world, [LookAction(target="brass_key")])
    assert missing.results[0].valid is False
    assert missing.results[0].reason == "target_not_visible"


def test_talk_greeting_topics_flags_and_errors(world, engine: GameEngine) -> None:
    state = initial_state_from_world(world)

    not_here = engine.execute_actions(state, world, [TalkAction(npc="tomas")])
    assert not_here.results[0].valid is False
    assert not_here.results[0].reason == "npc_not_in_room"

    unknown_npc = engine.execute_actions(state, world, [TalkAction(npc="ghost")])
    assert unknown_npc.results[0].valid is False
    assert unknown_npc.results[0].reason == "unknown_npc"

    in_alcove = engine.execute_actions(
        state,
        world,
        [
            MoveAction(direction="east"),
            TalkAction(npc="tomas"),
            TalkAction(npc="tomas", topic="flint"),  # alias for 'beacon'
        ],
    )
    assert [r.valid for r in in_alcove.results] == [True, True, True]
    assert "Wool" in in_alcove.results[1].message or "Cloak" in in_alcove.results[1].message
    assert in_alcove.new_state.flags.get("heard_beacon_hint") is True

    bad_topic = engine.execute_actions(
        in_alcove.new_state,
        world,
        [TalkAction(npc="tomas", topic="astronomy")],
    )
    assert bad_topic.results[0].valid is False
    assert bad_topic.results[0].reason == "unknown_topic"


def test_use_wrong_location_unusable_and_already_used(world, engine: GameEngine) -> None:
    state = initial_state_from_world(world)

    # Take torn_note (no use rules) -> item_not_usable
    s1 = engine.execute_actions(state, world, [TakeAction(item="torn_note"), UseAction(item="torn_note")])
    assert [r.valid for r in s1.results] == [True, False]
    assert s1.results[1].reason == "item_not_usable"

    # Using signal_flint in alcove -> wrong_location
    s2 = engine.execute_actions(
        s1.new_state,
        world,
        [
            MoveAction(direction="east"),
            TradeAction(npc="tomas", operation=TradeOperation.BUY, item="signal_flint"),
            UseAction(item="signal_flint"),
        ],
    )
    assert [r.valid for r in s2.results] == [True, True, False]
    assert s2.results[2].reason == "wrong_location"

    # Using brass_key twice in courtyard -> second returns already_used
    s3 = state.isolated_copy()
    s3.room_items["cellar"].remove("brass_key")
    s3.inventory.append("brass_key")
    r_double = engine.execute_actions(s3, world, [UseAction(item="brass_key"), UseAction(item="brass_key")])
    assert [r.valid for r in r_double.results] == [True, False]
    assert r_double.results[1].reason == "already_used"


def test_sell_refused_and_drop_not_held(world, engine: GameEngine) -> None:
    state = initial_state_from_world(world)
    res = engine.execute_actions(state, world, [DropAction(item="brass_key")])
    assert res.results[0].valid is False
    assert res.results[0].reason == "item_not_in_inventory"

    # Wool cloak is not in Tomas's buy_prices -> merchant_refuses_item
    s = engine.execute_actions(
        state,
        world,
        [
            MoveAction(direction="east"),
            TradeAction(npc="tomas", operation=TradeOperation.BUY, item="wool_cloak"),
            TradeAction(npc="tomas", operation=TradeOperation.SELL, item="wool_cloak"),
        ],
    )
    assert [r.valid for r in s.results] == [True, True, False]
    assert s.results[2].reason == "merchant_refuses_item"
