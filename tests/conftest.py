"""Shared pytest fixtures configuring isolated DB, storage, and ephemeral crypto secrets."""

from __future__ import annotations

import secrets
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.config import reset_settings_cache
from backend.database import models  # noqa: F401
from backend.database.db import Base, configure_database, get_engine, get_session_factory
from backend.database.seed import seed_all


@pytest.fixture()
def test_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_memoryguard.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)

    fernet_key = Fernet.generate_key().decode("utf-8")
    jwt_secret = secrets.token_urlsafe(48)

    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("MEMORYGUARD_ENCRYPTION_KEY", fernet_key)
    monkeypatch.setenv("JWT_SECRET_KEY", jwt_secret)
    monkeypatch.setenv("STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("LLM_DEV_MODE", "false")
    monkeypatch.setenv("RATE_LIMIT_REQUESTS_PER_MINUTE", "1000")

    reset_settings_cache()
    configure_database(f"sqlite:///{db_file}")

    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    db = get_session_factory()()
    try:
        seed_all(db, include_sample_users=True)
    finally:
        db.close()

    yield {"db_file": db_file, "storage_dir": storage_dir, "fernet_key": fernet_key}

    engine.dispose()
    reset_settings_cache()


@pytest.fixture()
def client(test_env):
    app = create_app()
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db_session(test_env):
    db = get_session_factory()()
    try:
        yield db
    finally:
        db.close()
