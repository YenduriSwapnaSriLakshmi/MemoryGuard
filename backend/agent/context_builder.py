"""Intent-aware context builder fetching only authorized context matching the user's request."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from backend.database.models import Message, User
from backend.detection.detector import HybridDetector
from backend.healthcare.document_analysis_service import DocumentAnalysisService
from backend.memory.retrieval_manager import PrivacyAwareRetrievalManager

_UUID_PATTERN = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)

_SENSITIVE_REDACT_TYPES = {
    "PASSWORD",
    "CVV",
    "API_KEY",
    "AUTH_TOKEN",
    "PRIVATE_KEY",
    "DATE_OF_BIRTH",
    "EMAIL",
    "PHONE_NUMBER",
    "ADDRESS",
    "PAYMENT_CARD",
    "BANK_ACCOUNT",
    "SSN",
    "AADHAAR",
    "PAN",
    "GOV_ID",
    "MEDICAL_RECORD_ID",
    "INSURANCE_POLICY_NUMBER",
    "CLAIM_ID",
    "HEALTHCARE_INSURANCE_ID",
    "DIAGNOSIS_CLINICAL",
    "PRESCRIPTION_MED",
    "BLOOD_GROUP",
    "MEDICAL_TEST_RESULT",
    "SCAN_FINDING",
    "IP_ADDRESS",
}

_SECRET_REDACT_TYPES = {"PASSWORD", "CVV", "API_KEY", "AUTH_TOKEN", "PRIVATE_KEY"}


class ContextBuilder:
    """Selects bounded, intent-scoped healthcare or MemoryGuard context without cross-contamination."""

    def __init__(
        self,
        retrieval_manager: PrivacyAwareRetrievalManager | None = None,
        document_analysis_service: DocumentAnalysisService | None = None,
        detector: HybridDetector | None = None,
    ) -> None:
        self.retrieval_manager = retrieval_manager or PrivacyAwareRetrievalManager()
        self.document_analysis_service = document_analysis_service or DocumentAnalysisService()
        self.detector = detector or HybridDetector()

    def sanitize_for_llm(self, text: str) -> str:
        """Redact sensitive PII, medical identifiers, financial data, and credentials before LLM prompt construction."""
        if not text:
            return text
        detections = [
            d for d in self.detector.detect(text) if d.get("type") in _SENSITIVE_REDACT_TYPES
        ]
        return HybridDetector.redact_text(text, detections)

    def sanitize_secrets_only(self, text: str) -> str:
        """Redact authentication credentials before persisting conversational message history."""
        if not text:
            return text
        detections = [
            d for d in self.detector.detect(text) if d.get("type") in _SECRET_REDACT_TYPES
        ]
        return HybridDetector.redact_text(text, detections)

    @staticmethod
    def identify_request_type(user_message: str) -> str:
        lower = user_message.lower().strip()

        # 1. Memory Sensitivity Score / privacy analysis requests take precedence
        if any(
            phrase in lower
            for phrase in (
                "memory sensitivity score",
                "sensitivity score",
                "mss",
                "privacy analysis",
                "analyze sensitivity",
                "check sensitivity",
                "detect sensitive",
                "sensitivity of my document",
            )
        ):
            return "mss_analysis"

        # 2. Conversational memory recall (tolerant of common phrasing/typos)
        if any(
            phrase in lower
            for phrase in (
                "remember about me",
                "remmebr about me",
                "do you remember",
                "do you remmebr",
                "know about me",
                "about me",
                "my memories",
                "my preferences",
            )
        ):
            return "memory_recall"

        # 3. Uploaded document summary / inspection
        if any(
            phrase in lower
            for phrase in (
                "summarize",
                "summary of my",
                "medical report",
                "hospital bill",
                "discharge summary",
                "lab report",
                "prescription",
                "uploaded document",
                "my document",
                "my report",
            )
        ):
            return "document_summary"

        # 4. General MemoryGuard privacy architecture questions
        if any(phrase in lower for phrase in ("memoryguard", "privacy", "encryption", "audit log")):
            return "privacy_explanation"

        return "general"

    @staticmethod
    def _extract_inline_text_for_mss(user_message: str) -> str | None:
        match = re.search(r"(?i)(?:calculate|score|analyze|check)\s+(?:the\s+)?(?:mss|sensitivity)\s*(?:for|of)\s*:\s*(.+)$", user_message.strip())
        if match and match.group(1).strip():
            return match.group(1).strip()
        return None

    def build_context(
        self,
        db: Session,
        *,
        user: User,
        user_message: str,
        conversation_id: str | None = None,
        document_id: str | None = None,
    ) -> dict[str, Any]:
        request_type = self.identify_request_type(user_message)

        extracted_doc_id = document_id
        if not extracted_doc_id:
            uuid_match = _UUID_PATTERN.search(user_message)
            if uuid_match:
                extracted_doc_id = uuid_match.group(0)

        # Always retrieve permitted conversational memories strictly via MemoryGuard
        retrieval_outcome = self.retrieval_manager.retrieve_memories(
            db,
            authenticated_user_id=user.id,
            query=user_message,
            limit=8,
            allow_authorized_decryption=False,
        )

        context_snapshot: dict[str, Any] = {
            "request_type": request_type,
            "memories": retrieval_outcome["memories"],
            "memory_retrieval_meta": {
                "returned": len(retrieval_outcome["memories"]),
                "withheld_protected": retrieval_outcome["withheld_count"],
                "expired_skipped": retrieval_outcome["expired_count"],
            },
        }
        if request_type not in {"memory_recall", "mss_analysis"}:
            context_snapshot["user_name"] = user.full_name

        # Intent-scoped context injection: NEVER inject insurance policies unless intent is policy_inquiry
        if request_type == "mss_analysis":
            inline_text = self._extract_inline_text_for_mss(user_message)
            if inline_text and not extracted_doc_id:
                mss_analysis = self.document_analysis_service.analyze_text_privacy(
                    db, user=user, text=inline_text
                )
            else:
                mss_analysis = self.document_analysis_service.analyze_document_privacy(
                    db, user=user, document_id=extracted_doc_id
                )
            context_snapshot["mss_definition"] = (
                "Memory Sensitivity Score (MSS) is a proposed 0-10 research scoring mechanism "
                "in MemoryGuard that combines detected entity sensitivity, confidence, domain risk "
                "(identifiability, financial, medical, security), and entity co-occurrence to determine "
                "privacy policy actions (STORE, MASK, ENCRYPT, TEMPORARY, or DISCARD)."
            )
            context_snapshot["mss_analysis"] = mss_analysis

        elif request_type == "document_summary":
            context_snapshot["documents"] = self.document_analysis_service.summarize_document(
                db, user=user, document_id=extracted_doc_id
            )

        elif request_type == "privacy_explanation":
            context_snapshot["privacy_overview"] = (
                "MemoryGuard enforces hybrid Regex + spaCy NER detection, a 0-10 Memory Sensitivity Score (MSS), "
                "configurable policy actions (STORE, MASK, ENCRYPT, TEMPORARY, DISCARD), Fernet encryption, "
                "and sanitized audit logging."
            )

        # Bounded recent conversation turns — never inject raw turns on memory_recall,
        # and always redact sensitive entities from prior turns before sending to LLM.
        recent_history: list[dict[str, str]] = []
        if conversation_id and request_type != "memory_recall":
            msgs = (
                db.query(Message)
                .filter(Message.conversation_id == conversation_id, Message.user_id == user.id)
                .order_by(Message.created_at.desc())
                .limit(8)
                .all()
            )
            for msg in reversed(msgs):
                safe_content = (
                    self.sanitize_for_llm(msg.content) if msg.role == "user" else msg.content
                )
                recent_history.append({"role": msg.role, "content": safe_content})

        return {
            "request_type": request_type,
            "context_snapshot": context_snapshot,
            "recent_history": recent_history,
        }
