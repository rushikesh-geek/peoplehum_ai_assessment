"""Phase 0 scaffold verification tests."""

from pathlib import Path


def test_project_skeleton_exists(project_root: Path) -> None:
    """Verify core architectural packages and configuration templates are present."""
    required_paths = [
        "app/__init__.py",
        "app/api/__init__.py",
        "app/domain/__init__.py",
        "app/engine/__init__.py",
        "app/ai/__init__.py",
        "app/world/__init__.py",
        "app/persistence/__init__.py",
        "app/observability/__init__.py",
        "eval/__init__.py",
        "docs/ARCHITECTURE.md",
        ".env.example",
        "Makefile",
        "requirements.txt",
    ]
    for rel in required_paths:
        assert (project_root / rel).exists(), f"Missing expected scaffold file: {rel}"
