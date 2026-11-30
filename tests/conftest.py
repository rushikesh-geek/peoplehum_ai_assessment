"""Shared pytest fixtures and environment helpers for LANTERN tests."""

from __future__ import annotations

from pathlib import Path
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def project_root() -> Path:
    """Return the repository root path."""
    return PROJECT_ROOT


@pytest.fixture
def fixtures_dir() -> Path:
    """Return the test fixtures directory path."""
    return FIXTURES_DIR
