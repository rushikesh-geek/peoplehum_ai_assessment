"""Application runtime container and FastAPI dependency injection."""

from __future__ import annotations

from dataclasses import dataclass
import httpx
from fastapi import Request
from sqlalchemy import Engine

from app.ai.client import LocalLLMClient
from app.ai.narrator import StoryNarrator
from app.ai.parser import IntentParser
from app.config import Settings
from app.domain.models import WorldDefinition
from app.engine.executor import GameEngine
from app.observability.logger import JsonlTraceWriter, configure_logging
from app.persistence.database import build_sqlite_engine, create_session_factory
from app.persistence.repository import SessionRepository
from app.persistence.session_service import GameSessionService
from app.world.loader import load_configured_world


@dataclass
class RuntimeContainer:
    """Holds singleton runtime components for an application instance."""

    settings: Settings
    world: WorldDefinition
    service: GameSessionService
    db_engine: Engine

    def close(self) -> None:
        """Dispose pooled database connections cleanly."""
        self.db_engine.dispose()


def build_runtime_container(
    settings: Settings | None = None,
    *,
    llm_transport: httpx.BaseTransport | None = None,
) -> RuntimeContainer:
    """Load config & world (fail-fast), initialize SQLite, AI pipeline, and engine."""
    cfg = settings or Settings.from_env()
    logger = configure_logging(cfg.log_level)

    world = load_configured_world(cfg)
    if world.is_non_authoritative_fixture:
        logger.warning(
            "Running with NON-AUTHORITATIVE DEVELOPMENT FIXTURE (%s). "
            "Replace with official world.yaml before evaluation/submission.",
            world.source_path,
        )
    else:
        logger.info("Loaded authoritative world '%s' from %s", world.metadata.title, world.source_path)

    db_engine = build_sqlite_engine(cfg.database_url)
    session_factory = create_session_factory(db_engine)
    repository = SessionRepository(session_factory)

    llm_client = LocalLLMClient(cfg, transport=llm_transport)
    parser = IntentParser(cfg, client=llm_client)
    narrator = StoryNarrator(cfg, client=llm_client)
    game_engine = GameEngine()
    trace_writer = JsonlTraceWriter(cfg.trace_log_path)

    service = GameSessionService(
        settings=cfg,
        world=world,
        repository=repository,
        parser=parser,
        narrator=narrator,
        engine=game_engine,
        trace_writer=trace_writer,
    )
    return RuntimeContainer(settings=cfg, world=world, service=service, db_engine=db_engine)


def get_runtime_container(request: Request) -> RuntimeContainer:
    """Retrieve initialized RuntimeContainer from FastAPI app state."""
    container: RuntimeContainer | None = getattr(request.app.state, "container", None)
    if container is None:
        container = build_runtime_container(getattr(request.app.state, "custom_settings", None))
        request.app.state.container = container
    return container
