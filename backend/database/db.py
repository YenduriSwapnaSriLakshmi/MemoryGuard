
"""SQLAlchemy database engine, session factory, and base declarative class."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.config import get_settings


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


def create_db_engine(database_url: str | None = None, echo: bool | None = None) -> Engine:
    settings = get_settings()
    url = database_url or settings.database_url
    use_echo = settings.db_echo if echo is None else echo

    if url.startswith("sqlite"):
        return create_engine(
            url,
            echo=use_echo,
            connect_args={"check_same_thread": False},
            future=True,
        )

    return create_engine(
        url,
        echo=use_echo,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=2,
        max_overflow=1,
        future=True,
    )


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = create_db_engine()
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(
            bind=get_engine(),
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )
    return _SessionLocal


def configure_database(database_url: str) -> None:
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()

    _engine = create_db_engine(database_url=database_url)
    _SessionLocal = sessionmaker(
        bind=_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )


def get_db() -> Generator[Session, None, None]:
    db = get_session_factory()()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
