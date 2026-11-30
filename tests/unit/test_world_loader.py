"""Unit tests for WorldLoader and WorldValidator."""

from __future__ import annotations

from pathlib import Path
import pytest
import yaml

from app.config import Settings
from app.domain.exceptions import WorldConfigError, WorldValidationError
from app.world.loader import load_configured_world, load_world_from_file


def test_load_dev_fixture_requires_explicit_opt_in(fixtures_dir: Path) -> None:
    fixture = fixtures_dir / "dev_non_authoritative_world.yaml"
    with pytest.raises(WorldConfigError, match="non-authoritative"):
        load_world_from_file(fixture, allow_non_authoritative=False)

    world = load_world_from_file(fixture, allow_non_authoritative=True)
    assert world.is_non_authoritative_fixture is True
    assert world.initial_state.room == "courtyard"
    assert world.initial_state.health == 10
    assert world.initial_state.coins == 5
    assert world.rules.inventory_capacity == 5


def test_load_configured_world_fails_when_official_missing_and_fixture_disabled(tmp_path: Path) -> None:
    settings = Settings.from_env(root=tmp_path)
    with pytest.raises(WorldConfigError, match="Official world configuration not found"):
        load_configured_world(settings)


def test_load_configured_world_allows_dev_fixture_only_with_env_flag(
    tmp_path: Path, fixtures_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALLOW_DEV_FIXTURE", "1")
    monkeypatch.setenv(
        "DEV_FIXTURE_WORLD_PATH",
        str(fixtures_dir / "dev_non_authoritative_world.yaml"),
    )
    settings = Settings.from_env(root=tmp_path)
    world = load_configured_world(settings)
    assert world.is_non_authoritative_fixture is True


def _load_fixture_dict(fixtures_dir: Path) -> dict:
    return yaml.safe_load((fixtures_dir / "dev_non_authoritative_world.yaml").read_text(encoding="utf-8"))


def test_validator_rejects_broken_exit_reference(tmp_path: Path, fixtures_dir: Path) -> None:
    data = _load_fixture_dict(fixtures_dir)
    data["rooms"]["courtyard"]["exits"]["east"]["target_room"] = "nonexistent_room"
    p = tmp_path / "broken.yaml"
    p.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(WorldValidationError, match="unknown room 'nonexistent_room'"):
        load_world_from_file(p, allow_non_authoritative=True)


def test_validator_rejects_unknown_locked_door_key(tmp_path: Path, fixtures_dir: Path) -> None:
    data = _load_fixture_dict(fixtures_dir)
    data["rooms"]["courtyard"]["exits"]["west"]["key_item"] = "phantom_key"
    p = tmp_path / "broken_key.yaml"
    p.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(WorldValidationError, match="unknown key_item 'phantom_key'"):
        load_world_from_file(p, allow_non_authoritative=True)


def test_validator_rejects_duplicate_item_placement(tmp_path: Path, fixtures_dir: Path) -> None:
    data = _load_fixture_dict(fixtures_dir)
    data["rooms"]["alcove"]["items"].append("brass_key")
    p = tmp_path / "dup_item.yaml"
    p.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(WorldValidationError, match="Item conservation violated"):
        load_world_from_file(p, allow_non_authoritative=True)


def test_validator_rejects_unplaced_item(tmp_path: Path, fixtures_dir: Path) -> None:
    data = _load_fixture_dict(fixtures_dir)
    data["rooms"]["cellar"]["items"].remove("iron_crowbar")
    p = tmp_path / "missing_item.yaml"
    p.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(WorldValidationError, match="Item conservation violated"):
        load_world_from_file(p, allow_non_authoritative=True)


def test_validator_rejects_malformed_yaml(tmp_path: Path) -> None:
    p = tmp_path / "malformed.yaml"
    p.write_text("rooms: [unclosed", encoding="utf-8")
    with pytest.raises(WorldConfigError, match="Malformed YAML"):
        load_world_from_file(p, allow_non_authoritative=True)
