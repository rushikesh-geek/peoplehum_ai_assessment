"""FastAPI application entrypoint, error handlers, and static frontend mounting."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.dependencies import build_runtime_container
from app.api.routes import router as api_router
from app.config import Settings
from app.domain.exceptions import (
    InvalidRequestError,
    InvariantViolationError,
    ModelOutputError,
    ModelUnavailableError,
    SaveLoadError,
    SessionNotFoundError,
)


def create_app(
    settings: Settings | None = None,
    *,
    llm_transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    """Build and configure the FastAPI application."""

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if getattr(application.state, "container", None) is None:
            application.state.container = build_runtime_container(
                settings,
                llm_transport=llm_transport,
            )
        try:
            yield
        finally:
            c = getattr(application.state, "container", None)
            if c is not None:
                c.close()

    application = FastAPI(
        title="LANTERN — AI Game Master",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.state.custom_settings = settings
    if settings is not None:
        application.state.container = build_runtime_container(
            settings,
            llm_transport=llm_transport,
        )

    @application.exception_handler(RequestValidationError)
    async def _validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={"detail": "Invalid request payload or missing required fields.", "errors": exc.errors()},
        )

    @application.exception_handler(InvalidRequestError)
    async def _invalid_request_handler(_request: Request, exc: InvalidRequestError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @application.exception_handler(SessionNotFoundError)
    async def _session_not_found_handler(_request: Request, exc: SessionNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @application.exception_handler(SaveLoadError)
    async def _save_load_handler(_request: Request, exc: SaveLoadError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @application.exception_handler(ModelUnavailableError)
    async def _model_unavailable_handler(_request: Request, exc: ModelUnavailableError) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": "Local AI model is unavailable or timed out. Game state was not modified."},
        )

    @application.exception_handler(ModelOutputError)
    async def _model_output_handler(_request: Request, exc: ModelOutputError) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": "Local AI model produced an invalid response. Game state was not modified."},
        )

    @application.exception_handler(InvariantViolationError)
    async def _invariant_handler(_request: Request, _exc: InvariantViolationError) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"detail": "Game engine integrity check prevented an invalid state transition."},
        )

    application.include_router(api_router)

    frontend_dir = (settings.project_root if settings else Path(__file__).resolve().parent.parent) / "frontend"
    if frontend_dir.exists():
        for subdir in ("css", "js", "assets"):
            subpath = frontend_dir / subdir
            if subpath.exists():
                application.mount(f"/{subdir}", StaticFiles(directory=str(subpath)), name=subdir)

        @application.get("/", include_in_schema=False)
        def serve_index() -> FileResponse:
            return FileResponse(str(frontend_dir / "index.html"))

    return application


app = create_app()
