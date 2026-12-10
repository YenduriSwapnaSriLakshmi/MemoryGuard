"""Dashboard overview endpoint aggregating authorized documents, memories, and privacy audit telemetry."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.database.db import get_db
from backend.database.models import AuditLog, HealthcareDocument, Memory, User
from backend.dependencies import get_current_user

router = APIRouter(tags=["Dashboard"])


@router.get("/api/dashboard")
def dashboard(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return real-time document and MemoryGuard privacy overview for the authenticated user."""
    docs = (
        db.query(HealthcareDocument)
        .filter(HealthcareDocument.user_id == current_user.id)
        .order_by(HealthcareDocument.created_at.desc())
        .all()
    )
    active_memories = (
        db.query(Memory)
        .filter(Memory.user_id == current_user.id, Memory.status == "active")
        .all()
    )
    discarded_count = (
        db.query(func.count(AuditLog.id))
        .filter(AuditLog.user_id == current_user.id, AuditLog.discard_status.is_(True))
        .scalar()
        or 0
    )

    activities: list[dict[str, Any]] = []
    for d in docs[:5]:
        activities.append(
            {
                "id": f"doc-{d.id}",
                "type": "document",
                "title": f"Document uploaded: {d.original_filename}",
                "status": d.processing_status,
                "timestamp": d.created_at.isoformat(),
            }
        )

    recent_audits = (
        db.query(AuditLog)
        .filter(AuditLog.user_id == current_user.id)
        .order_by(AuditLog.created_at.desc())
        .limit(5)
        .all()
    )
    for a in recent_audits:
        activities.append(
            {
                "id": f"audit-{a.id}",
                "type": "privacy",
                "title": f"{a.event_type}: {a.decision_reason}",
                "status": a.policy_action or "PERMITTED",
                "timestamp": a.created_at.isoformat(),
            }
        )
    activities.sort(key=lambda item: item["timestamp"], reverse=True)

    return {
        "user": {
            "id": current_user.id,
            "full_name": current_user.full_name,
            "role": current_user.role,
        },
        "stats": {
            "total_documents": len(docs),
            "active_memories": len(active_memories),
            "encrypted_memories": sum(1 for m in active_memories if m.is_encrypted),
            "discarded_attempts": int(discarded_count),
        },
        "recent_activities": activities[:8],
    }
