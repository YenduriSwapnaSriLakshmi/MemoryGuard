"""Privacy-Aware Retrieval Manager: sole authorized gateway between AI Agent and Memory DB."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import timezone
from typing import Any

from sqlalchemy.orm import Session

from backend.audit.audit_logger import AuditLogger
from backend.database.db import utc_now
from backend.database.models import Memory
from backend.privacy.encryption import EncryptionDecryptionError, EncryptionManager


@dataclass
class RetrievedMemory:
    """Safe memory representation authorized for AI agent context."""

    memory_id: str
    category: str
    content: str
    sensitivity_score: float
    policy_action: str
    was_decrypted: bool


class PrivacyAwareRetrievalManager:
    """Enforces ownership, status, expiration, policy checks, and selective authorized decryption."""

    PROHIBITED_CATEGORIES = {"credential_secret", "government_identifier"}
    PROHIBITED_ACTIONS = {"DISCARD"}

    def __init__(self, encryption_manager: EncryptionManager | None = None) -> None:
        self._encryption_manager = encryption_manager

    def _get_encryption(self) -> EncryptionManager:
        if self._encryption_manager is None:
            self._encryption_manager = EncryptionManager()
        return self._encryption_manager

    @staticmethod
    def _is_expired(memory: Memory, now) -> bool:
        if memory.expires_at is None:
            return False
        exp = memory.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        return exp <= now

    @staticmethod
    def _relevance_score(query: str, memory: Memory) -> float:
        if not query:
            return 1.0
        q_lower = query.lower()
        if any(
            phrase in q_lower
            for phrase in ("remember about me", "what do you know", "my preferences", "about me")
        ):
            return 1.0
        q_tokens = {tok for tok in q_lower.split() if len(tok) > 2}
        mem_text = f"{memory.memory_category} {memory.safe_summary} {memory.content}".lower()
        overlap = sum(1 for tok in q_tokens if tok in mem_text)
        return 0.5 + overlap

    def decrypt_authorized_memory(
        self,
        db: Session,
        *,
        authenticated_user_id: str,
        memory_id: str,
        purpose: str = "authorized_assistance",
    ) -> str | None:
        """Decrypt a single memory ONLY if ownership, status, expiration, and policy permit."""
        mem = db.query(Memory).filter(Memory.memory_id == memory_id).first()
        if mem is None:
            return None
        if mem.user_id != authenticated_user_id:
            AuditLogger.log_event(
                db,
                user_id=authenticated_user_id,
                memory_id=memory_id,
                event_type="UNAUTHORIZED_DECRYPTION_ATTEMPT",
                decision_reason="Blocked cross-user decryption attempt.",
                retrieval_decision="DENIED_CROSS_USER",
                commit=True,
            )
            return None
        if (
            mem.status != "active"
            or self._is_expired(mem, utc_now())
            or mem.policy_action in self.PROHIBITED_ACTIONS
            or mem.memory_category in self.PROHIBITED_CATEGORIES
        ):
            return None
        if not mem.is_encrypted or not mem.encrypted_payload:
            return None
        try:
            decrypted = self._get_encryption().decrypt(mem.encrypted_payload)
        except EncryptionDecryptionError:
            return None

        AuditLogger.log_event(
            db,
            user_id=authenticated_user_id,
            memory_id=mem.memory_id,
            event_type="AUTHORIZED_MEMORY_DECRYPTION",
            detected_entity_category=mem.memory_category,
            mss_score=mem.sensitivity_score,
            policy_action=mem.policy_action,
            decision_reason=f"Authorized selective decryption completed ({purpose}).",
            encryption_status=True,
            retrieval_decision="AUTHORIZED_DECRYPTED",
            commit=True,
        )
        return decrypted

    def retrieve_memories(
        self,
        db: Session,
        *,
        authenticated_user_id: str,
        requested_user_id: str | None = None,
        query: str = "",
        limit: int = 8,
        allow_authorized_decryption: bool = False,
    ) -> dict[str, Any]:
        """Return only safe, active, non-expired, policy-permitted memories for the authenticated user."""
        started = time.perf_counter()

        # Cross-user access prevention
        if requested_user_id is not None and requested_user_id != authenticated_user_id:
            AuditLogger.log_event(
                db,
                user_id=authenticated_user_id,
                event_type="RETRIEVAL_DENIED_CROSS_USER",
                decision_reason="Blocked attempt to retrieve memories belonging to another user.",
                retrieval_decision="DENIED_CROSS_USER",
                processing_duration_ms=(time.perf_counter() - started) * 1000.0,
                commit=True,
            )
            return {
                "memories": [],
                "withheld_count": 0,
                "expired_count": 0,
                "blocked": True,
                "reason": "Cross-user memory access denied.",
            }

        now = utc_now()
        candidates = (
            db.query(Memory)
            .filter(Memory.user_id == authenticated_user_id, Memory.status == "active")
            .order_by(Memory.created_at.desc())
            .all()
        )

        permitted: list[tuple[float, RetrievedMemory]] = []
        withheld_count = 0
        expired_count = 0

        for mem in candidates:
            # 1. Expiration check
            if self._is_expired(mem, now):
                mem.status = "expired"
                mem.encrypted_payload = None
                expired_count += 1
                AuditLogger.log_event(
                    db,
                    user_id=authenticated_user_id,
                    memory_id=mem.memory_id,
                    event_type="MEMORY_EXPIRED_ON_RETRIEVAL",
                    detected_entity_category=mem.memory_category,
                    mss_score=mem.sensitivity_score,
                    policy_action=mem.policy_action,
                    decision_reason="Expired memory blocked and purged during retrieval.",
                    retrieval_decision="BLOCKED_EXPIRED",
                    commit=False,
                )
                continue

            # 2. Mandatory discard / prohibited categories check
            if mem.policy_action in self.PROHIBITED_ACTIONS or mem.memory_category in self.PROHIBITED_CATEGORIES:
                withheld_count += 1
                continue

            # 3. Encrypted memories are withheld unless explicitly authorized AND necessary
            if mem.is_encrypted:
                if not allow_authorized_decryption or not mem.encrypted_payload:
                    withheld_count += 1
                    continue
                try:
                    decrypted_content = self._get_encryption().decrypt(mem.encrypted_payload)
                except EncryptionDecryptionError:
                    withheld_count += 1
                    continue
                rel = self._relevance_score(query, mem)
                permitted.append(
                    (
                        rel,
                        RetrievedMemory(
                            memory_id=mem.memory_id,
                            category=mem.memory_category,
                            content=decrypted_content,
                            sensitivity_score=mem.sensitivity_score,
                            policy_action=mem.policy_action,
                            was_decrypted=True,
                        ),
                    )
                )
                continue

            # 4. Masked memories: financial/gov remain withheld even if masked; contact/address/personal are safe masked tokens
            if mem.is_masked and mem.memory_category in {"financial", "government_identifier"}:
                withheld_count += 1
                continue

            rel = self._relevance_score(query, mem)
            permitted.append(
                (
                    rel,
                    RetrievedMemory(
                        memory_id=mem.memory_id,
                        category=mem.memory_category,
                        content=mem.content,
                        sensitivity_score=mem.sensitivity_score,
                        policy_action=mem.policy_action,
                        was_decrypted=False,
                    ),
                )
            )

        permitted.sort(key=lambda pair: pair[0], reverse=True)
        selected = [item for _, item in permitted[:limit]]

        duration_ms = (time.perf_counter() - started) * 1000.0
        AuditLogger.log_event(
            db,
            user_id=authenticated_user_id,
            event_type="MEMORY_RETRIEVAL",
            decision_reason=(
                f"Authorized retrieval returned {len(selected)} permitted memories; "
                f"withheld {withheld_count} protected/restricted; expired {expired_count}."
            ),
            retrieval_decision="PERMITTED" if selected or withheld_count == 0 else "FILTERED",
            processing_duration_ms=duration_ms,
            metadata={
                "returned_count": len(selected),
                "withheld_count": withheld_count,
                "expired_count": expired_count,
            },
            commit=True,
        )

        return {
            "memories": [
                {
                    "memory_id": m.memory_id,
                    "category": m.category,
                    "content": m.content,
                    "sensitivity_score": m.sensitivity_score,
                    "policy_action": m.policy_action,
                    "was_decrypted": m.was_decrypted,
                }
                for m in selected
            ],
            "withheld_count": withheld_count,
            "expired_count": expired_count,
            "blocked": False,
        }
