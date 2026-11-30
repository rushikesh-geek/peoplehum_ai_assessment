"""Structured JSONL logger and application log setup."""

from __future__ import annotations

import logging
from pathlib import Path
from threading import Lock


def configure_logging(level: str = "INFO") -> logging.Logger:
    """Configure concise structured application logging."""
    logger = logging.getLogger("lantern")
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    return logger


class JsonlTraceWriter:
    """Thread-safe append-only JSONL trace log writer."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = Lock()

    def write_line(self, json_line: str) -> None:
        """Append a single serialized JSON line safely."""
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(json_line + "\n")
