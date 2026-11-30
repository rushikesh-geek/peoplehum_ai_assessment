"""YAML world loader with strict isolation for non-authoritative dev fixtures."""

from __future__ import annotations

from pathlib import Path
import yaml
from pydantic import ValidationError

from app.config import Settings
from app.domain.exceptions import WorldConfigError, WorldValidationError
from app.domain.models import WorldDefinition
from app.world.validator import validate_world


def load_world_from_file(path: Path, *, allow_non_authoritative: bool = False) -> WorldDefinition:
    """Load and validate a WorldDefinition from an explicit YAML file path."""
    if not path.exists() or not path.is_file():
        raise WorldConfigError(f"World configuration file does not exist: {path}")

    try:
        raw_text = path.read_text(encoding="utf-8")
        raw_data = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        raise WorldConfigError(f"Malformed YAML in world file '{path}': {exc}") from exc
    except OSError as exc:
        raise WorldConfigError(f"Unable to read world file '{path}': {exc}") from exc

    if not isinstance(raw_data, dict):
        raise WorldValidationError(f"World file '{path}' must parse to a YAML mapping at root.")

    try:
        world = WorldDefinition.model_validate(raw_data)
    except ValidationError as exc:
        raise WorldValidationError(f"World schema validation error in '{path}':\n{exc}") from exc

    is_non_auth = not world.metadata.authoritative
    if is_non_auth and not allow_non_authoritative:
        raise WorldConfigError(
            f"World file '{path}' is marked non-authoritative (metadata.authoritative=false), "
            "and ALLOW_DEV_FIXTURE is disabled. Supply the official world.yaml or opt in explicitly."
        )

    world = world.model_copy(
        update={
            "is_non_authoritative_fixture": is_non_auth,
            "source_path": str(path),
        }
    )
    validate_world(world)
    return world


def load_configured_world(settings: Settings) -> WorldDefinition:
    """Load the authoritative world.yaml, or explicit dev fixture if opted in."""
    if settings.world_path.exists():
        return load_world_from_file(
            settings.world_path,
            allow_non_authoritative=settings.allow_dev_fixture,
        )

    if settings.allow_dev_fixture:
        if not settings.dev_fixture_world_path.exists():
            raise WorldConfigError(
                f"ALLOW_DEV_FIXTURE=1 is set, but fixture file is missing: {settings.dev_fixture_world_path}"
            )
        return load_world_from_file(
            settings.dev_fixture_world_path,
            allow_non_authoritative=True,
        )

    raise WorldConfigError(
        f"Official world configuration not found at '{settings.world_path}'. "
        "Place the official starter-kit world.yaml there, or set ALLOW_DEV_FIXTURE=1 "
        "for local development against the non-authoritative fixture."
    )
