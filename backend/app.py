"""FastAPI application entry point for MemoryGuard Healthcare Insurance Platform."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api import (
    auth,
    chat,
    conversations,
    documents,
    healthcare,
    privacy,
)
from backend.audit.audit_logger import install_sensitive_log_filter
from backend.config import PROJECT_ROOT, get_settings
from backend.database import models  # noqa: F401
from backend.database.db import Base, get_engine, get_session_factory
from backend.database.seed import seed_all
from backend.memory.lifecycle import periodic_expiration_worker

logger = logging.getLogger("memoryguard")


def _resolve_frontend_dist() -> Path | None:
    for candidate in (PROJECT_ROOT / "frontend_dist", PROJECT_ROOT / "frontend" / "dist"):
        if candidate.is_dir() and (candidate / "index.html").is_file():
            return candidate
    return None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize logging, DB tables/seed data, storage, and expiration worker."""
    install_sensitive_log_filter()
    settings = get_settings()
    _ = settings.storage_path
    Base.metadata.create_all(bind=get_engine())

    db = get_session_factory()()
    try:
        seed_all(db, include_sample_users=(settings.app_env != "production"))
    except Exception as exc:
        logger.warning("Startup seed check skipped safely: %s", exc)
    finally:
        db.close()

    logger.info("Starting %s in %s mode", settings.app_name, settings.app_env)
    lifecycle_task = asyncio.create_task(periodic_expiration_worker(interval_seconds=1800))
    try:
        yield
    finally:
        lifecycle_task.cancel()
        try:
            await lifecycle_task
        except asyncio.CancelledError:
            pass
        logger.info("Shutting down %s", settings.app_name)


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="MemoryGuard Healthcare Insurance API",
        description=(
            "Healthcare insurance management platform with an independently enforced "
            "MemoryGuard privacy layer for conversational AI memory."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    app.include_router(auth.router)
    app.include_router(healthcare.router)
    app.include_router(documents.router)
    app.include_router(conversations.router)
    app.include_router(chat.router)
    app.include_router(chat.admin_llm_router)
    app.include_router(privacy.router)

    @app.get("/api/health", tags=["System"])
    def health_check() -> dict[str, str]:
        return {
            "status": "ok",
            "service": settings.app_name,
            "environment": settings.app_env,
        }

    dist_dir = _resolve_frontend_dist()
    if dist_dir is not None:
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            if full_path.startswith("api/") or full_path == "api":
                raise HTTPException(status_code=404, detail="Not Found")
            target = (dist_dir / full_path).resolve()
            if full_path and target.is_file() and str(target).startswith(str(dist_dir.resolve())):
                return FileResponse(str(target))
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app()
