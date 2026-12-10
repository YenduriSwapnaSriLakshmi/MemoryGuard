"""MemoryGuard memory analysis and user-authorized memory management endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database.db import get_db
from backend.database.models import Memory, MemoryEntity, User
from backend.dependencies import get_current_user, require_admin
from backend.memory.lifecycle import cleanup_expired_memories
from backend.memory.memory_manager import MemoryManager

router = APIRouter(tags=["MemoryGuard Memories"])


class MemoryAnalyzeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    category: str | None = Field(default=None, max_length=64)
    conversation_id: str | None = None
    persist: bool = True


class MemoryEntityMetadata(BaseModel):
    id: str
    entity_type: str
    sensitivity_category: str
    detection_source: str
    confidence: float
    redacted_label: str


class MemoryMetadataResponse(BaseModel):
    memory_id: str
    memory_category: str
    safe_summary: str
    display_content: str
    sensitivity_score: float
    mss_breakdown: dict[str, Any] | None = None
    policy_action: str
    policy_reason: str
    is_encrypted: bool
    is_masked: bool
    status: str
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None = None
    entities: list[MemoryEntityMetadata] = []


class MemoryListResponse(BaseModel):
    items: list[MemoryMetadataResponse]
    total: int
    page: int
    page_size: int


def _serialize_memory(memory: Memory, entities: list[MemoryEntity]) -> MemoryMetadataResponse:
    # Never expose raw encrypted payloads or decrypted sensitive text via REST API
    if memory.is_encrypted:
        display_content = "[Encrypted by MemoryGuard — Protected Payload Hidden]"
    else:
        display_content = memory.content

    return MemoryMetadataResponse(
        memory_id=memory.memory_id,
        memory_category=memory.memory_category,
        safe_summary=memory.safe_summary,
        display_content=display_content,
        sensitivity_score=memory.sensitivity_score,
        mss_breakdown=memory.mss_breakdown,
        policy_action=memory.policy_action,
        policy_reason=memory.policy_reason,
        is_encrypted=memory.is_encrypted,
        is_masked=memory.is_masked,
        status=memory.status,
        created_at=memory.created_at,
        updated_at=memory.updated_at,
        expires_at=memory.expires_at,
        entities=[
            MemoryEntityMetadata(
                id=e.id,
                entity_type=e.entity_type,
                sensitivity_category=e.sensitivity_category,
                detection_source=e.detection_source,
                confidence=e.confidence,
                redacted_label=e.redacted_label,
            )
            for e in entities
        ],
    )


@router.post("/api/memory/analyze")
def analyze_memory(
    payload: MemoryAnalyzeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    manager = MemoryManager()
    if payload.persist:
        if payload.category:
            result = manager.process_candidate(
                db,
                user_id=current_user.id,
                raw_content=payload.text,
                memory_category=payload.category,
                conversation_id=payload.conversation_id,
            )
            return {"mode": "direct", "results": [result]}
        results = manager.analyze_and_store_conversation(
            db,
            user_id=current_user.id,
            user_message=payload.text,
            conversation_id=payload.conversation_id,
        )
        return {"mode": "conversation_analysis", "results": results}

    # Dry-run inspection without persisting
    detections = manager.detector.detect(payload.text, include_metadata=True)
    category = payload.category or "general_preference"
    mss_result = manager.mss_calculator.calculate(category, detections)
    decision = manager.policy_engine.evaluate(mss_result, detections, memory_category=category)
    return {
        "mode": "dry_run",
        "results": [
            {
                "stored": False,
                "category": category,
                "mss": mss_result.to_dict(),
                "decision": decision.to_dict(),
                "detected_entities": [
                    {
                        "type": d["type"],
                        "confidence": d["confidence"],
                        "category": d.get("sensitivity_category"),
                    }
                    for d in detections
                ],
            }
        ],
    }


@router.get("/api/memories", response_model=MemoryListResponse)
def list_memories(
    category: str | None = None,
    policy_action: str | None = None,
    min_score: float | None = Query(default=None, ge=0.0, le=10.0),
    max_score: float | None = Query(default=None, ge=0.0, le=10.0),
    search: str | None = None,
    status_filter: str | None = Query(default="active", alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MemoryListResponse:
    manager = MemoryManager()
    items, total = manager.list_memories(
        db,
        user_id=current_user.id,
        category=category,
        policy_action=policy_action,
        min_score=min_score,
        max_score=max_score,
        search=search,
        status_filter=status_filter if status_filter != "all" else None,
        page=page,
        page_size=page_size,
    )
    mem_ids = [m.memory_id for m in items]
    entities_by_mem: dict[str, list[MemoryEntity]] = {mid: [] for mid in mem_ids}
    if mem_ids:
        entities = db.query(MemoryEntity).filter(MemoryEntity.memory_id.in_(mem_ids)).all()
        for ent in entities:
            entities_by_mem.setdefault(ent.memory_id, []).append(ent)

    return MemoryListResponse(
        items=[_serialize_memory(m, entities_by_mem.get(m.memory_id, [])) for m in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/api/memories/{memory_id}", response_model=MemoryMetadataResponse)
def get_memory_detail(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MemoryMetadataResponse:
    manager = MemoryManager()
    memory = manager.get_memory_for_user(db, user_id=current_user.id, memory_id=memory_id)
    entities = db.query(MemoryEntity).filter(MemoryEntity.memory_id == memory.memory_id).all()
    return _serialize_memory(memory, entities)


@router.delete("/api/memories/{memory_id}", status_code=status.HTTP_200_OK)
def delete_memory(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    manager = MemoryManager()
    manager.delete_memory(db, user_id=current_user.id, memory_id=memory_id)
    return {"message": "Memory deleted and audit log updated."}


@router.post("/api/admin/maintenance/cleanup-expired")
def run_cleanup_expired(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    return cleanup_expired_memories(db)
