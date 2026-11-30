"""Unit tests for centralized GameState InvariantChecker."""

from __future__ import annotations

from pathlib import Path
import pytest

from app.domain.exceptions import InvariantViolationError
from app.domain.invariants import InvariantChecker
from app.domain.state import initial_state_from_world
from app.world.loader import load_world_from_file


@pytest.fixture
def dev_world(fixtures_dir: Path):
    return load_world_from_file(
        fixtures_dir / "dev_non_authoritative_world.yaml",
        allow_non_authoritative=True,
    )


def test_initial_state_satisfies_all_invariants(dev_world) -> None:
    state = initial_state_from_world(dev_world)
    InvariantChecker.verify(state, dev_world)


def test_invariant_checker_catches_negative_coins(dev_world) -> None:
    state = initial_state_from_world(dev_world)
    state.coins = -1
    with pytest.raises(InvariantViolationError, match="Coins cannot be negative"):
        InvariantChecker.verify(state, dev_world)


def test_invariant_checker_catches_health_out_of_bounds(dev_world) -> None:
    state = initial_state_from_world(dev_world)
    state.health = 11
    with pytest.raises(InvariantViolationError, match="outside bounds"):
        InvariantChecker.verify(state, dev_world)


def test_invariant_checker_catches_inventory_capacity_overflow(dev_world) -> None:
    state = initial_state_from_world(dev_world)
    # Move 6 items into inventory to trigger capacity error (while preserving item uniqueness)
    moved = ["rusty_coin_pouch", "chalk_stick", "torn_note", "copper_compass", "brass_key", "iron_crowbar"]
    for room_items in state.room_items.values():
        for item in moved:
            if item in room_items:
                room_items.remove(item)
    state.inventory.extend(moved)
    with pytest.raises(InvariantViolationError, match="exceeds capacity"):
        InvariantChecker.verify(state, dev_world)


def test_invariant_checker_catches_non_consumable_consumption(dev_world) -> None:
    state = initial_state_from_world(dev_world)
    state.room_items["cellar"].remove("brass_key")
    state.consumed_items.append("brass_key")
    with pytest.raises(InvariantViolationError, match="Non-consumable item"):
        InvariantChecker.verify(state, dev_world)


def test_invariant_checker_catches_zero_health_with_playing_status(dev_world) -> None:
    state = initial_state_from_world(dev_world)
    state.health = 0
    state.status = "playing"
    with pytest.raises(InvariantViolationError, match="expected 'lost'"):
        InvariantChecker.verify(state, dev_world)
