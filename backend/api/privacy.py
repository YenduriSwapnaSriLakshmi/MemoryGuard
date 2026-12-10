"""Privacy Dashboard and Audit History API endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.database.db import get_db
from backend.database.models import (
    AuditLog,
    DocumentEntityAnalysis,
    HealthcareDocument,
    Memory,
    MemoryEntity,
    User,
)
from backend.dependencies import get_current_user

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


@router.get("/api/privacy/dashboard")
def get_privacy_dashboard(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return real database privacy & document analysis telemetry for the authenticated user."""
    user_memories = db.query(Memory).filter(Memory.user_id == current_user.id).all()
    active_memories = [m for m in user_memories if m.status == "active"]

    docs = db.query(HealthcareDocument).filter(HealthcareDocument.user_id == current_user.id).all()
    doc_name_by_id = {d.id: d.original_filename for d in docs}
    doc_entities = (
        db.query(DocumentEntityAnalysis)
        .filter(DocumentEntityAnalysis.user_id == current_user.id)
        .order_by(DocumentEntityAnalysis.created_at.desc())
        .all()
    )

    total_documents_processed = sum(1 for d in docs if d.processing_status in {"completed", "ocr_warning"})
    total_memories = len(user_memories)
    approved_memories = sum(1 for m in active_memories if m.policy_action == "STORE")
    encrypted_memories = sum(1 for m in active_memories if m.is_encrypted)
    masked_memories = sum(1 for m in active_memories if m.is_masked)
    temporary_memories = sum(1 for m in active_memories if m.policy_action == "TEMPORARY")
    protected_memories = sum(
        1 for m in active_memories if m.is_encrypted or m.is_masked or m.policy_action == "TEMPORARY"
    )

    discarded_attempts = (
        db.query(func.count(AuditLog.id))
        .filter(AuditLog.user_id == current_user.id, AuditLog.discard_status.is_(True))
        .scalar()
        or 0
    )

    memory_ids = [m.memory_id for m in user_memories]
    mem_entities_count = 0
    if memory_ids:
        mem_entities_count = (
            db.query(func.count(MemoryEntity.id))
            .filter(MemoryEntity.memory_id.in_(memory_ids))
            .scalar()
            or 0
        )

    # Combine document-level entity telemetry with memory-level counts when doc_entities exist
    entities_masked = sum(1 for e in doc_entities if e.policy_action == "MASK")
    entities_encrypted = sum(1 for e in doc_entities if e.policy_action == "ENCRYPT")
    entities_discarded = sum(1 for e in doc_entities if e.policy_action == "DISCARD")
    entities_stored = sum(1 for e in doc_entities if e.policy_action == "STORE")
    total_sensitive_entities_detected = len(doc_entities) if doc_entities else int(mem_entities_count)

    # Average MSS across evaluated entities and memories
    mss_values = [e.mss_score for e in doc_entities]
    if not mss_values:
        mss_values = [m.sensitivity_score for m in user_memories]
    discard_scores = [
        row[0]
        for row in db.query(AuditLog.mss_score)
        .filter(
            AuditLog.user_id == current_user.id,
            AuditLog.discard_status.is_(True),
            AuditLog.mss_score.isnot(None),
        )
        .all()
    ]
    all_scores = mss_values + (discard_scores if not doc_entities else [])
    average_mss = round(sum(all_scores) / len(all_scores), 2) if all_scores else 0.0

    # Sensitivity classification distribution
    sensitivity_buckets = {
        "Low (0-2)": 0,
        "Moderate (3-4)": 0,
        "Sensitive (5-6)": 0,
        "Highly sensitive (7-8)": 0,
        "Critical (9-10)": 0,
    }
    score_series = [e.mss_score for e in doc_entities] if doc_entities else [m.sensitivity_score for m in active_memories]
    for s in score_series:
        if s < 3.0:
            sensitivity_buckets["Low (0-2)"] += 1
        elif s < 5.0:
            sensitivity_buckets["Moderate (3-4)"] += 1
        elif s < 7.0:
            sensitivity_buckets["Sensitive (5-6)"] += 1
        elif s < 9.0:
            sensitivity_buckets["Highly sensitive (7-8)"] += 1
        else:
            sensitivity_buckets["Critical (9-10)"] += 1

    # Never expose actual sensitive content in the privacy dashboard table
    decision_rows = [
        {
            "memory_id": mem.memory_id,
            "memory_description": mem.safe_summary,
            "category": mem.memory_category,
            "sensitivity_score": mem.sensitivity_score,
            "policy_action": mem.policy_action,
            "encryption_status": mem.is_encrypted,
            "is_masked": mem.is_masked,
            "memory_status": mem.status,
            "created_date": mem.created_at.isoformat(),
            "expiration_date": mem.expires_at.isoformat() if mem.expires_at else None,
        }
        for mem in sorted(user_memories, key=lambda m: m.created_at, reverse=True)[:50]
    ]

    document_privacy_analysis = [
        {
            "id": e.id,
            "document_id": e.document_id,
            "document_name": doc_name_by_id.get(e.document_id, "Document"),
            "entity_type": e.entity_type,
            "sensitivity_category": e.sensitivity_category,
            "confidence": e.confidence,
            "mss_score": e.mss_score,
            "classification": e.classification,
            "action": e.policy_action,
            "reason": e.decision_reason,
            "redacted_label": e.redacted_label,
            "created_at": e.created_at.isoformat(),
        }
        for e in doc_entities[:100]
    ]

    recent_audits = (
        db.query(AuditLog)
        .filter(AuditLog.user_id == current_user.id)
        .order_by(AuditLog.created_at.desc())
        .limit(20)
        .all()
    )

    return {
        "metrics": {
            "total_documents_processed": total_documents_processed,
            "total_memories": total_memories,
            "approved_memories": approved_memories,
            "approved_memories_stored": len(active_memories),
            "protected_memories": protected_memories,
            "encrypted_memories": encrypted_memories,
            "masked_memories": masked_memories,
            "temporary_memories": temporary_memories,
            "discarded_attempts": int(discarded_attempts),
            "entities_masked": entities_masked,
            "entities_encrypted": entities_encrypted,
            "entities_discarded": entities_discarded,
            "entities_stored": entities_stored,
            "sensitive_entities_detected": int(total_sensitive_entities_detected),
            "average_mss": average_mss,
        },
        "sensitivity_distribution": [
            {"band": band, "count": count} for band, count in sensitivity_buckets.items()
        ],
        "policy_distribution": [
            {"action": "STORE", "count": entities_stored if doc_entities else approved_memories},
            {"action": "MASK", "count": entities_masked if doc_entities else masked_memories},
            {"action": "ENCRYPT", "count": entities_encrypted if doc_entities else encrypted_memories},
            {"action": "TEMPORARY", "count": temporary_memories},
            {"action": "DISCARD", "count": entities_discarded if doc_entities else int(discarded_attempts)},
        ],
        "document_privacy_analysis": document_privacy_analysis,
        "decisions_table": decision_rows,
        "recent_audit_events": [
            {
                "id": a.id,
                "event_type": a.event_type,
                "detected_entity_category": a.detected_entity_category,
                "mss_score": a.mss_score,
                "policy_action": a.policy_action,
                "decision_reason": a.decision_reason,
                "encryption_status": a.encryption_status,
                "discard_status": a.discard_status,
                "retrieval_decision": a.retrieval_decision,
                "processing_duration_ms": a.processing_duration_ms,
                "created_at": a.created_at.isoformat(),
            }
            for a in recent_audits
        ],
    }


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
