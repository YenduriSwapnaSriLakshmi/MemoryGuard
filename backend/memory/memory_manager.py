"""MemoryGuard Memory Manager: CREATE, READ, UPDATE, DELETE, and EXPIRE with policy enforcement."""

from __future__ import annotations

import time
from datetime import timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.audit.audit_logger import AuditLogger
from backend.database.db import utc_now
from backend.database.models import Memory, MemoryEntity
from backend.detection.detector import HybridDetector, format_masked_entity
from backend.detection.rules import ENTITY_TO_CATEGORY
from backend.memory.analyzer import MemoryAnalyzer
from backend.privacy.encryption import EncryptionManager
from backend.privacy.mss import MSSCalculator
from backend.privacy.policy_engine import PrivacyPolicyEngine


def _build_safe_summary(category: str, action: str, content: str, detections: list[dict]) -> str:
    entity_types = sorted({d["type"] for d in detections})
    if action == "DISCARD":
        types_str = ", ".join(entity_types) if entity_types else category
        return f"Discarded restricted content ({types_str})"
    if action == "ENCRYPT":
        types_str = ", ".join(entity_types) if entity_types else category
        return f"Encrypted protected {category.replace('_', ' ')} ({types_str})"
    if action == "TEMPORARY":
        return f"Temporary {category.replace('_', ' ')} context"
    if action == "MASK":
        return HybridDetector.mask_text(content, detections)[:280]
    return content[:280]


class MemoryManager:
    """Enforces MemoryGuard detection, MSS, policy engine, AES-256-GCM encryption, and audit logging."""

    def __init__(
        self,
        detector: HybridDetector | None = None,
        mss_calculator: MSSCalculator | None = None,
        policy_engine: PrivacyPolicyEngine | None = None,
        analyzer: MemoryAnalyzer | None = None,
        encryption_manager: EncryptionManager | None = None,
    ) -> None:
        self.detector = detector or HybridDetector()
        self.mss_calculator = mss_calculator or MSSCalculator()
        self.policy_engine = policy_engine or PrivacyPolicyEngine()
        self.analyzer = analyzer or MemoryAnalyzer(detector=self.detector)
        self._encryption_manager = encryption_manager

    def _get_encryption(self) -> EncryptionManager:
        if self._encryption_manager is None:
            self._encryption_manager = EncryptionManager()
        return self._encryption_manager

    def process_candidate(
        self,
        db: Session,
        *,
        user_id: str,
        raw_content: str,
        memory_category: str = "general_preference",
        conversation_id: str | None = None,
        document_id: str | None = None,
    ) -> dict[str, Any]:
        """Evaluate a candidate memory through MemoryGuard and persist or discard accordingly."""
        started = time.perf_counter()
        detections = self.detector.detect(raw_content, include_metadata=True)
        mss_result = self.mss_calculator.calculate(memory_category, detections)
        decision = self.policy_engine.evaluate(mss_result, detections, memory_category=memory_category)

        detected_categories = sorted(
            {
                str(d.get("sensitivity_category") or ENTITY_TO_CATEGORY.get(d["type"], "personal_identifier"))
                for d in detections
            }
        )
        category_summary = ", ".join(detected_categories) if detected_categories else memory_category
        duration_ms = (time.perf_counter() - started) * 1000.0

        # Mandatory / critical DISCARD: never persist sensitive payload
        if decision.action == "DISCARD":
            AuditLogger.log_event(
                db,
                user_id=user_id,
                memory_id=None,
                event_type="MEMORY_DISCARDED",
                detected_entity_category=category_summary,
                mss_score=mss_result.score,
                policy_action="DISCARD",
                decision_reason=decision.reason,
                encryption_status=False,
                discard_status=True,
                retrieval_decision="BLOCKED",
                processing_duration_ms=duration_ms,
                metadata={
                    "entity_types": sorted({d["type"] for d in detections}),
                    **({"document_id": document_id} if document_id else {}),
                },
                commit=True,
            )
            return {
                "stored": False,
                "memory_id": None,
                "category": memory_category,
                "mss": mss_result.to_dict(),
                "decision": decision.to_dict(),
                "detected_entities": [
                    {"type": d["type"], "confidence": d["confidence"], "category": d.get("sensitivity_category")}
                    for d in detections
                ],
                "safe_summary": _build_safe_summary(memory_category, "DISCARD", raw_content, detections),
            }

        safe_summary = _build_safe_summary(memory_category, decision.action, raw_content, detections)
        now = utc_now()
        expires_at = None
        if decision.ttl_hours is not None:
            expires_at = now + timedelta(hours=decision.ttl_hours)
        elif decision.ttl_days is not None and decision.ttl_days > 0:
            expires_at = now + timedelta(days=decision.ttl_days)

        encrypted_payload: str | None = None
        encryption_alg: str | None = None
        key_version: str | None = None

        if decision.encrypted:
            enc = self._get_encryption()
            encrypted_payload = enc.encrypt(raw_content)
            meta = enc.encryption_metadata()
            encryption_alg = meta["algorithm"]
            key_version = meta["key_version"]
            stored_content = HybridDetector.redact_text(raw_content, detections)
            if stored_content == raw_content:
                stored_content = f"[ENCRYPTED_{memory_category.upper()}]"
        elif decision.masked:
            stored_content = HybridDetector.mask_text(raw_content, detections)
        else:
            stored_content = raw_content.strip()

        # Deduplicate after applying masking/redaction so identical safe summaries aren't repeated
        existing = (
            db.query(Memory)
            .filter(
                Memory.user_id == user_id,
                Memory.status == "active",
                Memory.content == stored_content,
                Memory.policy_action == decision.action,
            )
            .first()
        )
        if existing is not None:
            return {
                "stored": True,
                "memory_id": existing.memory_id,
                "category": existing.memory_category,
                "mss": mss_result.to_dict(),
                "decision": decision.to_dict(),
                "detected_entities": [
                    {"type": d["type"], "confidence": d["confidence"], "category": d.get("sensitivity_category")}
                    for d in detections
                ],
                "safe_summary": existing.safe_summary,
                "protected_content": existing.content if not existing.is_encrypted else None,
                "expires_at": existing.expires_at.isoformat() if existing.expires_at else None,
            }

        memory = Memory(
            user_id=user_id,
            source_conversation_id=conversation_id,
            memory_category=memory_category,
            content=stored_content,
            encrypted_payload=encrypted_payload,
            safe_summary=safe_summary,
            encryption_alg=encryption_alg,
            key_version=key_version,
            sensitivity_score=mss_result.score,
            mss_breakdown=mss_result.to_dict(),
            policy_action=decision.action,
            policy_reason=decision.reason,
            is_encrypted=decision.encrypted,
            is_masked=decision.masked,
            status="active",
            expires_at=expires_at,
        )
        db.add(memory)
        db.flush()

        for det in detections:
            masked_preview = format_masked_entity(str(det["type"]), str(det.get("entity", "")))
            db.add(
                MemoryEntity(
                    memory_id=memory.memory_id,
                    entity_type=det["type"],
                    sensitivity_category=str(
                        det.get("sensitivity_category") or ENTITY_TO_CATEGORY.get(det["type"], "personal_identifier")
                    ),
                    detection_source=str(det.get("source", "hybrid")),
                    confidence=float(det["confidence"]),
                    start_offset=int(det["start"]),
                    end_offset=int(det["end"]),
                    redacted_label=masked_preview[:120],
                )
            )

        AuditLogger.log_event(
            db,
            user_id=user_id,
            memory_id=memory.memory_id,
            event_type=f"MEMORY_{decision.action}",
            detected_entity_category=category_summary,
            mss_score=mss_result.score,
            policy_action=decision.action,
            decision_reason=decision.reason,
            encryption_status=decision.encrypted,
            discard_status=False,
            retrieval_decision="OWNER_AUTHORIZED" if not decision.encrypted else "PROTECTED_ENCRYPTED",
            processing_duration_ms=duration_ms,
            metadata={
                "entity_types": sorted({d["type"] for d in detections}),
                "band": mss_result.band,
                **({"document_id": document_id} if document_id else {}),
            },
            commit=True,
        )

        db.refresh(memory)
        return {
            "stored": True,
            "memory_id": memory.memory_id,
            "category": memory.memory_category,
            "mss": mss_result.to_dict(),
            "decision": decision.to_dict(),
            "detected_entities": [
                {"type": d["type"], "confidence": d["confidence"], "category": d.get("sensitivity_category")}
                for d in detections
            ],
            "safe_summary": memory.safe_summary,
            "protected_content": memory.content if not memory.is_encrypted else None,
            "expires_at": memory.expires_at.isoformat() if memory.expires_at else None,
        }

    def analyze_and_store_conversation(
        self,
        db: Session,
        *,
        user_id: str,
        user_message: str,
        conversation_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Extract candidates from a user message and evaluate each independently via MemoryGuard."""
        candidates = self.analyzer.analyze(user_message)
        results: list[dict[str, Any]] = []
        for candidate in candidates:
            outcome = self.process_candidate(
                db,
                user_id=user_id,
                raw_content=candidate.content,
                memory_category=candidate.category,
                conversation_id=conversation_id,
            )
            results.append(outcome)
        return results

    def process_document_candidates(
        self,
        db: Session,
        *,
        user_id: str,
        extracted_text: str,
        document_id: str,
    ) -> list[dict[str, Any]]:
        """Extract useful candidates from document OCR/PDF text and store only MemoryGuard-approved memories."""
        candidates = self.analyzer.extract_document_candidates(extracted_text)
        results: list[dict[str, Any]] = []
        for candidate in candidates:
            outcome = self.process_candidate(
                db,
                user_id=user_id,
                raw_content=candidate.content,
                memory_category=candidate.category,
                document_id=document_id,
            )
            results.append(outcome)
        return results

    def list_memories(
        self,
        db: Session,
        *,
        user_id: str,
        category: str | None = None,
        policy_action: str | None = None,
        min_score: float | None = None,
        max_score: float | None = None,
        search: str | None = None,
        status_filter: str | None = "active",
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Memory], int]:
        """List authorized memory metadata/descriptions for owner; never returns encrypted_payload."""
        query = db.query(Memory).filter(Memory.user_id == user_id)
        if status_filter:
            query = query.filter(Memory.status == status_filter)
        if category:
            query = query.filter(Memory.memory_category == category)
        if policy_action:
            query = query.filter(Memory.policy_action == policy_action)
        if min_score is not None:
            query = query.filter(Memory.sensitivity_score >= min_score)
        if max_score is not None:
            query = query.filter(Memory.sensitivity_score <= max_score)
        if search:
            like = f"%{search.strip()}%"
            query = query.filter(
                (Memory.safe_summary.ilike(like)) | (Memory.memory_category.ilike(like))
            )

        total = query.count()
        items = (
            query.order_by(Memory.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return items, total

    def get_memory_for_user(self, db: Session, *, user_id: str, memory_id: str) -> Memory:
        """Fetch memory metadata verifying ownership."""
        memory = db.query(Memory).filter(Memory.memory_id == memory_id).first()
        if memory is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found.")
        if memory.user_id != user_id:
            AuditLogger.log_event(
                db,
                user_id=user_id,
                memory_id=memory_id,
                event_type="UNAUTHORIZED_MEMORY_ACCESS",
                decision_reason="Blocked cross-user memory access attempt.",
                retrieval_decision="DENIED_OWNERSHIP",
                commit=True,
            )
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
        return memory

    def update_memory_content(
        self,
        db: Session,
        *,
        user_id: str,
        memory_id: str,
        new_content: str,
    ) -> dict[str, Any]:
        """Re-evaluate updated content through MemoryGuard before saving."""
        memory = self.get_memory_for_user(db, user_id=user_id, memory_id=memory_id)
        memory.status = "superseded"
        db.flush()
        return self.process_candidate(
            db,
            user_id=user_id,
            raw_content=new_content,
            memory_category=memory.memory_category,
            conversation_id=memory.source_conversation_id,
        )

    def delete_memory(self, db: Session, *, user_id: str, memory_id: str) -> None:
        """Delete user-owned memory and record an audit event."""
        memory = self.get_memory_for_user(db, user_id=user_id, memory_id=memory_id)
        category = memory.memory_category
        score = memory.sensitivity_score
        db.delete(memory)
        AuditLogger.log_event(
            db,
            user_id=user_id,
            memory_id=memory_id,
            event_type="MEMORY_DELETED",
            detected_entity_category=category,
            mss_score=score,
            policy_action="DELETE",
            decision_reason="Authorized user deleted memory record.",
            encryption_status=False,
            discard_status=False,
            retrieval_decision="DELETED_BY_OWNER",
            commit=True,
        )

    def expire_memory(self, db: Session, *, memory: Memory) -> None:
        """Mark a memory expired, purge encrypted payload, and log audit event."""
        memory.status = "expired"
        memory.encrypted_payload = None
        AuditLogger.log_event(
            db,
            user_id=memory.user_id,
            memory_id=memory.memory_id,
            event_type="MEMORY_EXPIRED",
            detected_entity_category=memory.memory_category,
            mss_score=memory.sensitivity_score,
            policy_action=memory.policy_action,
            decision_reason="Memory expired per retention policy; payload cleared.",
            encryption_status=False,
            discard_status=False,
            retrieval_decision="EXPIRED",
            commit=False,
        )
