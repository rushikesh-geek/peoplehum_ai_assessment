"""Domain-specific exception hierarchy for LANTERN."""

from __future__ import annotations


class LanternError(Exception):
    """Base exception for all LANTERN application errors."""


class WorldConfigError(LanternError):
    """Raised when the authoritative world configuration is missing or unreadable."""


class WorldValidationError(LanternError):
    """Raised when world YAML fails schema or referential-integrity validation."""


class InvariantViolationError(LanternError):
    """Raised when a post-action game state violates engine invariants."""


class InvalidRequestError(LanternError):
    """Raised for malformed requests or missing required fields (HTTP 400)."""


class SessionNotFoundError(LanternError):
    """Raised when a requested session ID does not exist (HTTP 404)."""


class ModelUnavailableError(LanternError):
    """Raised when the local LLM endpoint times out or is unreachable (HTTP 503)."""


class ModelOutputError(LanternError):
    """Raised when the LLM returns malformed or schema-invalid output."""


class SaveLoadError(LanternError):
    """Raised when saving or loading a named snapshot fails."""
