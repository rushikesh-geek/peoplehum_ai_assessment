"""Build and verify clean submission ZIP (< 25 MB) preserving .git and excluding artifacts."""

from __future__ import annotations

import argparse
from pathlib import Path
import zipfile

EXCLUDE_DIRS = {
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "venv",
    "ENV",
    "node_modules",
    "dist",
    "build",
    "htmlcov",
    ".mypy_cache",
    ".ruff_cache",
    "logs",  # excludes data/logs temporary files
}

EXCLUDE_FILES = {".env", ".env.local", ".coverage", "Thumbs.db", ".DS_Store"}
EXCLUDE_EXTS = {".pyc", ".pyo", ".db", ".db-shm", ".db-wal", ".sqlite", ".sqlite3", ".zip"}


def should_include(rel_path: Path) -> bool:
    parts = rel_path.parts
    if any(p in EXCLUDE_DIRS for p in parts):
        # Always include .git contents intact
        if parts[0] != ".git":
            return False
    if rel_path.name in EXCLUDE_FILES and parts[0] != ".git":
        return False
    if rel_path.suffix.lower() in EXCLUDE_EXTS and parts[0] != ".git":
        return False
    return True


def package_project(root: Path, output_zip: Path) -> tuple[int, int]:
    """Create submission archive and return (file_count, size_bytes)."""
    count = 0
    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(root)
            if not should_include(rel):
                continue
            zf.write(path, arcname=str(rel))
            count += 1
    size_bytes = output_zip.stat().st_size
    if size_bytes >= 25 * 1024 * 1024:
        raise RuntimeError(f"ZIP exceeds 25 MB limit: {size_bytes / (1024 * 1024):.2f} MB")
    return count, size_bytes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Package LANTERN submission ZIP.")
    parser.add_argument("--name", default="firstname-lastname", help="Archive base name (without .zip)")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    out_zip = repo_root / f"{args.name}.zip"
    files_added, size_b = package_project(repo_root, out_zip)
    print(f"Created {out_zip} ({files_added} files, {size_b / 1024:.1f} KB / {size_b / (1024 * 1024):.3f} MB)")
