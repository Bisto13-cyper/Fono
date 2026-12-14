"""Fono application entry point.

Run it with::

    uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

The server binds to localhost only and serves the frontend from the same
origin, so there is no CORS surface by default.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .api.errors import register_exception_handlers
from .api.routes import (
    backups,
    content,
    files,
    folders,
    health,
    index,
    integrations,
    items,
    organization,
    trash,
    vaults,
)
from .core.config import APP_NAME, VERSION, Settings, load_settings
from .core.security import OriginGuardMiddleware
from .services.vault_service import VaultManager

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = REPO_ROOT / "frontend"


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or load_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "logs").mkdir(parents=True, exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[
            logging.FileHandler(settings.log_path, encoding="utf-8"),
            logging.StreamHandler(),
        ],
        force=True,
    )

    app = FastAPI(
        title=f"{APP_NAME} API",
        version=VERSION,
        description=(
            "Local API for Fono, a local-first knowledge workspace. "
            "The filesystem is the source of truth; this API indexes it and "
            "performs safe file operations inside one Vault."
        ),
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )

    app.state.settings = settings
    app.state.vault_manager = VaultManager(settings)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins()),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    )
    app.add_middleware(OriginGuardMiddleware, extra_origins=settings.extra_origins)

    register_exception_handlers(app)

    app.include_router(health.router, prefix="/api")
    app.include_router(vaults.router, prefix="/api")
    app.include_router(files.router, prefix="/api")
    app.include_router(folders.router, prefix="/api")
    app.include_router(items.router, prefix="/api")
    app.include_router(trash.router, prefix="/api")
    app.include_router(content.router, prefix="/api")
    app.include_router(content.attachments_router, prefix="/api")
    app.include_router(organization.search_router, prefix="/api")
    app.include_router(organization.pages_router, prefix="/api")
    app.include_router(organization.tags_router, prefix="/api")
    app.include_router(organization.favorites_router, prefix="/api")
    app.include_router(organization.recent_router, prefix="/api")
    app.include_router(organization.templates_router, prefix="/api")
    app.include_router(organization.index_router, prefix="/api")
    app.include_router(organization.watcher_router, prefix="/api")
    app.include_router(organization.graph_router, prefix="/api")
    app.include_router(integrations.router, prefix="/api")
    app.include_router(backups.router, prefix="/api")
    app.include_router(backups.recovery_router, prefix="/api")
    app.include_router(index.router, prefix="/api")

    if FRONTEND_DIR.is_dir():
        app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")

    return app


app = create_app()
