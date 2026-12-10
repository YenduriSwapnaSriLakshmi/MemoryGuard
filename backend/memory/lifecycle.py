"""Memory lifecycle management and scheduled expiration cleanup."""

from __future__ import annotations

import asyncio
import logging
from datetime import timezone

from sqlalchemy.orm import Session

from backend.audit.audit_logger import AuditLogger
from backend.database.db import get_session_factory, utc_now
from backend.database.models import Memory

logger = logging.getLogger("memoryguard.memory.lifecycle")


def cleanup_expired_memories(db: Session) -> dict[str, int]:
    """Expire and purge payloads of memories whose retention deadline has passed."""
    now = utc_now()
    active_with_ttl = (
        db.query(Memory)
        .filter(Memory.status == "active", Memory.expires_at.isnot(None))
        .all()
    )

    expired_count = 0
    for mem in active_with_ttl:
        exp = mem.expires_at
        if exp is None:
            continue
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= now:
            mem.status = "expired"
            mem.encrypted_payload = None
            expired_count += 1
            AuditLogger.log_event(
                db,
                user_id=mem.user_id,
                memory_id=mem.memory_id,
                event_type="MEMORY_EXPIRED_CLEANUP",
                detected_entity_category=mem.memory_category,
                mss_score=mem.sensitivity_score,
                policy_action=mem.policy_action,
                decision_reason="Scheduled lifecycle cleanup expired memory and cleared payload.",
                encryption_status=False,
                discard_status=False,
                retrieval_decision="EXPIRED",
                commit=False,
            )

    if expired_count > 0:
        db.commit()
    return {"expired_count": expired_count, "checked_count": len(active_with_ttl)}


async def periodic_expiration_worker(interval_seconds: int = 3600) -> None:
    """Background asyncio task periodically running expiration cleanup."""
    while True:
        try:
            await asyncio.sleep(interval_seconds)
            db = get_session_factory()()
            try:
                result = cleanup_expired_memories(db)
                if result["expired_count"] > 0:
                    logger.info("Lifecycle cleanup expired %d memories.", result["expired_count"])
            finally:
                db.close()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Lifecycle cleanup worker encountered error: %s", exc)
