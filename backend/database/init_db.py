"""Database initialization and synthetic seed CLI utility."""

from __future__ import annotations

from backend.database.db import Base, get_engine, get_session_factory
from backend.database import models  # noqa: F401
from backend.database.seed import seed_all


def init_database(include_sample_users: bool = True) -> None:
    """Create tables if needed and populate synthetic seed data."""
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    db = get_session_factory()()
    try:
        seed_all(db, include_sample_users=include_sample_users)
    finally:
        db.close()


if __name__ == "__main__":
    init_database(include_sample_users=True)
    print("MemoryGuard database initialized and synthetic seed data loaded.")
