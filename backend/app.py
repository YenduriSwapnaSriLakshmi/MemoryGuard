
"""FastAPI application entry point for MemoryGuard Healthcare Insurance Platform."""

from __future__ import annotations

import asyncio
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api import (
    auth,
    chat,
    conversations,
    documents,
    healthcare,
    memories,
    privacy,
)
from backend.audit.audit_logger import install_sensitive_log_filter
from backend.config import get_settings
from backend.database import models  # noqa: F401
from backend.database.db import Base, get_engine
from backend.memory.lifecycle import periodic_expiration_worker

logger = logging.getLogger("memoryguard")


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="MemoryGuard Healthcare Insurance API",
        description=(
            "Healthcare insurance management platform with an independently enforced "
            "MemoryGuard privacy layer for conversational AI memory."
        ),
        version="1.0.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.on_event("startup")
    async def startup_event():
        install_sensitive_log_filter()
        _ = settings.storage_path
        Base.metadata.create_all(bind=get_engine())

        logger.info(
            "Starting %s in %s mode",
            settings.app_name,
            settings.app_env,
        )

        app.state.lifecycle_task = asyncio.create_task(
            periodic_expiration_worker(interval_seconds=1800)
        )

    @app.on_event("shutdown")
    async def shutdown_event():
        lifecycle_task = getattr(app.state, "lifecycle_task", None)

        if lifecycle_task is not None:
            lifecycle_task.cancel()
            try:
                await lifecycle_task
            except asyncio.CancelledError:
                pass

        logger.info("Shutting down %s", settings.app_name)

    app.include_router(auth.router)
    app.include_router(healthcare.router)
    app.include_router(documents.router)
    app.include_router(conversations.router)
    app.include_router(chat.router)
    app.include_router(chat.admin_llm_router)
    app.include_router(memories.router)
    app.include_router(privacy.router)

    @app.get("/api/health", tags=["System"])
    def health_check() -> dict[str, str]:
        return {
            "status": "ok",
            "service": settings.app_name,
            "environment": settings.app_env,
        }

    return app


app = create_app()
