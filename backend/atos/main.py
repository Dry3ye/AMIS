"""ATOS FastAPI application entry point."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from atos import __version__
from atos.api import journal_router
from atos.api import router as api_router
from atos.api.campaign_routes import router as campaign_router
from atos.api.deps import SettingsDep, get_settings
from atos.api.discovery import router as discovery_router
from atos.api.errors import install_error_handlers
from atos.api.history import router as history_router
from atos.api.ideas import router as ideas_router
from atos.api.intelligence import router as intelligence_router
from atos.api.mt5_demo_routes import router as mt5_demo_router
from atos.api.pine_lab import router as pine_router
from atos.api.pine_workbench import router as pine_workbench_router
from atos.api.request_context import AtosApplication
from atos.api.research_routes import router as research_router
from atos.api.routes import health as canonical_health
from atos.api.schemas import HealthResponse
from atos.api.studio import router as studio_router
from atos.db.migrate import migrate
from atos.observability import configure_logging
from atos.services import pine_workbench
from atos.services.discovery import recover

logger = logging.getLogger(__name__)

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Prepare the database once per process, not once per request."""
    settings = get_settings()
    configure_logging(settings.log_level)
    try:
        schema_version = migrate(settings.db_path)
        if schema_version >= 6:  # research_jobs first exists in migration 006
            recover(settings.db_path)
        if schema_version >= 11:
            pine_workbench.recover(settings.db_path)
            pine_workbench.start_worker(settings.db_path)
    except Exception as exc:
        logger.error("application.startup_failed", extra={"error_type": type(exc).__name__})
        raise
    logger.info("application.ready", extra={"version": __version__})
    try:
        yield
    finally:
        pine_workbench.stop_worker(settings.db_path)
        logger.info("application.stopped")


app = AtosApplication(
    title="ATOS",
    version=__version__,
    description="Algorithmic Trading Operating System — deterministic kernel, research-first.",
    lifespan=lifespan,
)

install_error_handlers(app)
app.include_router(api_router)
app.include_router(journal_router)
app.include_router(mt5_demo_router)
app.include_router(research_router)
app.include_router(campaign_router)
app.include_router(intelligence_router)
app.include_router(studio_router)
app.include_router(pine_router)
app.include_router(pine_workbench_router)
app.include_router(history_router)
app.include_router(ideas_router)
app.include_router(discovery_router)


@app.get("/api/health", response_model=HealthResponse, include_in_schema=False, deprecated=True)
def legacy_health(response: Response, settings: SettingsDep) -> HealthResponse:
    """Compatibility alias; both endpoints use the same readiness checks."""
    response.headers["Deprecation"] = "true"
    return canonical_health(response, settings)


if FRONTEND_DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> FileResponse:
        # Never let the SPA fallback mask an API 404 with a 200 HTML response.
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail=f"Not found: /{full_path}")
        return FileResponse(FRONTEND_DIST / "index.html")
