"""Application configuration loaded from environment variables."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int) -> int:
    if value is None or not value.strip():
        return default
    return int(value.strip())


def _parse_float(value: str | None, default: float) -> float:
    if value is None or not value.strip():
        return default
    return float(value.strip())


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for LANTERN."""

    project_root: Path
    app_host: str
    app_port: int
    log_level: str

    world_path: Path
    rules_path: Path
    allow_dev_fixture: bool
    dev_fixture_world_path: Path

    mock_llm: bool
    llm_base_url: str
    llm_model: str
    llm_api_key: str
    llm_timeout_seconds: float
    llm_max_retries: int
    llm_max_response_bytes: int
    llm_disable_thinking: bool
    llm_temperature: float

    database_url: str
    trace_log_path: Path

    max_input_chars: int
    max_actions_per_turn: int
    history_window_turns: int

    @classmethod
    def from_env(cls, root: Path | None = None) -> "Settings":
        """Build settings from environment variables with safe defaults."""
        project_root = (root or Path(__file__).resolve().parent.parent).resolve()

        def resolve_path(raw: str) -> Path:
            p = Path(raw)
            return p if p.is_absolute() else (project_root / p).resolve()

        return cls(
            project_root=project_root,
            app_host=os.getenv("APP_HOST", "0.0.0.0"),
            app_port=_parse_int(os.getenv("APP_PORT"), 8000),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            world_path=resolve_path(os.getenv("WORLD_PATH", "world.yaml")),
            rules_path=resolve_path(os.getenv("RULES_PATH", "RULES.md")),
            allow_dev_fixture=_parse_bool(os.getenv("ALLOW_DEV_FIXTURE"), False),
            dev_fixture_world_path=resolve_path(
                os.getenv(
                    "DEV_FIXTURE_WORLD_PATH",
                    "tests/fixtures/dev_non_authoritative_world.yaml",
                )
            ),
            mock_llm=_parse_bool(os.getenv("MOCK_LLM"), True),
            llm_base_url=os.getenv("LLM_BASE_URL", "http://localhost:11434/v1").rstrip("/"),
            llm_model=os.getenv("LLM_MODEL", "qwen3:4b"),
            llm_api_key=os.getenv("LLM_API_KEY", "none"),
            llm_timeout_seconds=_parse_float(os.getenv("LLM_TIMEOUT_SECONDS"), 25.0),
            llm_max_retries=_parse_int(os.getenv("LLM_MAX_RETRIES"), 1),
            llm_max_response_bytes=_parse_int(os.getenv("LLM_MAX_RESPONSE_BYTES"), 65536),
            llm_disable_thinking=_parse_bool(os.getenv("LLM_DISABLE_THINKING"), True),
            llm_temperature=_parse_float(os.getenv("LLM_TEMPERATURE"), 0.2),
            database_url=os.getenv("DATABASE_URL", "sqlite:///./data/game.db"),
            trace_log_path=resolve_path(os.getenv("TRACE_LOG_PATH", "data/logs/turns.jsonl")),
            max_input_chars=_parse_int(os.getenv("MAX_INPUT_CHARS"), 500),
            max_actions_per_turn=_parse_int(os.getenv("MAX_ACTIONS_PER_TURN"), 5),
            history_window_turns=_parse_int(os.getenv("HISTORY_WINDOW_TURNS"), 4),
        )
