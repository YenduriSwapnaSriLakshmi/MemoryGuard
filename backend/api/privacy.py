"""Audit History and Memory Lifecycle Maintenance API endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.database.db import get_db
from backend.database.models import AuditLog, User
from backend.dependencies import get_current_user, require_admin
from backend.memory.lifecycle import cleanup_expired_memories

router = APIRouter(tags=["MemoryGuard Privacy & Audit"])


class AuditLogResponse(BaseModel):
    id: str
    user_id: str
    memory_id: str | None
    event_type: str
    detected_entity_category: str | None
    mss_score: float | None
    policy_action: str | None
    decision_reason: str
    encryption_status: bool
    discard_status: bool
    retrieval_decision: str | None
    processing_duration_ms: float | None
    metadata_json: dict[str, Any] | None = None
    created_at: datetime


class AuditLogListResponse(BaseModel):
    items: list[AuditLogResponse]
    total: int
    page: int
    page_size: int


@router.get("/api/audit-logs", response_model=AuditLogListResponse)
def list_audit_logs(
    event_type: str | None = None,
    policy_action: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuditLogListResponse:
    """Return paginated sanitized audit logs authorized for the current user."""
    query = db.query(AuditLog).filter(AuditLog.user_id == current_user.id)
    if event_type:
        query = query.filter(AuditLog.event_type == event_type)
    if policy_action:
        query = query.filter(AuditLog.policy_action == policy_action)

    total = query.count()
    items = (
        query.order_by(AuditLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return AuditLogListResponse(
        items=[
            AuditLogResponse(
                id=a.id,
                user_id=a.user_id,
                memory_id=a.memory_id,
                event_type=a.event_type,
                detected_entity_category=a.detected_entity_category,
                mss_score=a.mss_score,
                policy_action=a.policy_action,
                decision_reason=a.decision_reason,
                encryption_status=a.encryption_status,
                discard_status=a.discard_status,
                retrieval_decision=a.retrieval_decision,
                processing_duration_ms=a.processing_duration_ms,
                metadata_json=a.metadata_json,
                created_at=a.created_at,
            )
            for a in items
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/api/admin/maintenance/cleanup-expired")
def run_cleanup_expired(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    return cleanup_expired_memories(db)
