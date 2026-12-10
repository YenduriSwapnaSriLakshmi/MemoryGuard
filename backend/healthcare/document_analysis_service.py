"""Dedicated healthcare document & privacy analysis service invoked by the AI agent and API."""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy.orm import Session

from backend.audit.audit_logger import AuditLogger
from backend.database.models import HealthcareDocument, User
from backend.detection.detector import HybridDetector
from backend.detection.rules import ENTITY_TO_CATEGORY
from backend.healthcare.document_service import DocumentService
from backend.memory.analyzer import MemoryAnalyzer
from backend.privacy.mss import MSSCalculator
from backend.privacy.policy_engine import PrivacyPolicyEngine


class DocumentAnalysisService:
    """Runs authorized document extraction retrieval, hybrid detection, MSS, and policy evaluation."""

    def __init__(
        self,
        detector: HybridDetector | None = None,
        mss_calculator: MSSCalculator | None = None,
        policy_engine: PrivacyPolicyEngine | None = None,
        memory_analyzer: MemoryAnalyzer | None = None,
    ) -> None:
        self.detector = detector or HybridDetector()
        self.mss_calculator = mss_calculator or MSSCalculator()
        self.policy_engine = policy_engine or PrivacyPolicyEngine()
        self.memory_analyzer = memory_analyzer or MemoryAnalyzer(detector=self.detector)

    @staticmethod
    def _resolve_document(
        db: Session, user: User, document_id: str | None = None
    ) -> HealthcareDocument | None:
        if document_id:
            return DocumentService.get_authorized_document(db, user, document_id)
        return (
            db.query(HealthcareDocument)
            .filter(HealthcareDocument.user_id == user.id)
            .order_by(HealthcareDocument.created_at.desc())
            .first()
        )

    @staticmethod
    def _sanitize_detections(detections: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Strip raw sensitive entity values while keeping type, category, source, and confidence."""
        sanitized: list[dict[str, Any]] = []
        for det in detections:
            ent_type = str(det.get("type", "UNKNOWN"))
            cat = str(
                det.get("sensitivity_category")
                or ENTITY_TO_CATEGORY.get(ent_type, "personal_identifier")
            )
            sanitized.append(
                {
                    "entity_type": ent_type,
                    "category": cat,
                    "confidence": round(float(det.get("confidence", 0.0)), 2),
                    "detection_source": str(det.get("source", "hybrid")),
                    "redacted_label": f"[{ent_type}_REDACTED]",
                }
            )
        return sanitized

    def analyze_document_privacy(
        self,
        db: Session,
        *,
        user: User,
        document_id: str | None = None,
    ) -> dict[str, Any]:
        """Retrieve authorized document text and compute real Hybrid Detection, MSS, and Policy decision."""
        started = time.perf_counter()
        doc = self._resolve_document(db, user, document_id=document_id)
        if doc is None:
            return {
                "has_document": False,
                "document_id": None,
                "document_name": None,
                "message": "No uploaded healthcare document was found for your account.",
            }

        extracted_text = DocumentService.get_authorized_extracted_text(doc)
        if not extracted_text:
            return {
                "has_document": True,
                "document_id": doc.id,
                "document_name": doc.original_filename,
                "document_type": doc.classification_label or doc.document_type,
                "extraction_available": False,
                "message": "Document exists, but no machine-readable text was extracted.",
            }

        detections = self.detector.detect(extracted_text, include_metadata=True)
        sanitized_entities = self._sanitize_detections(detections)
        detected_categories = sorted({e["category"] for e in sanitized_entities})
        detected_types = sorted({e["entity_type"] for e in sanitized_entities})

        memory_category = "medical_clinical"
        mss_result = self.mss_calculator.calculate(memory_category, detections)
        policy_decision = self.policy_engine.evaluate(
            mss_result, detections, memory_category=memory_category
        )

        # Healthcare documents must not automatically become long-term conversational memories
        candidates = self.memory_analyzer.analyze(extracted_text)
        eligible_for_long_term_memory = False
        eligibility_reason = (
            "Healthcare documents are kept separate from conversational memory and are not "
            "eligible for permanent long-term memory retention."
        )
        if policy_decision.action == "DISCARD":
            eligibility_reason = (
                "Not eligible: mandatory discard or extremely sensitive content detected."
            )

        duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        AuditLogger.log_event(
            db,
            user_id=user.id,
            memory_id=None,
            event_type="DOCUMENT_MSS_ANALYSIS",
            detected_entity_category=", ".join(detected_categories) or "none",
            mss_score=mss_result.score,
            policy_action=policy_decision.action,
            decision_reason=f"Analyzed document '{doc.original_filename}': {policy_decision.reason}",
            encryption_status=policy_decision.encrypted,
            discard_status=policy_decision.discarded,
            retrieval_decision="OWNER_DOCUMENT_SCORED",
            processing_duration_ms=duration_ms,
            metadata={"document_id": doc.id, "entity_types": detected_types},
            commit=True,
        )

        return {
            "has_document": True,
            "extraction_available": True,
            "document_id": doc.id,
            "document_name": doc.original_filename,
            "document_type": doc.classification_label or doc.document_type,
            "detected_entity_categories": detected_categories,
            "detected_entity_types": detected_types,
            "detected_entities": sanitized_entities,
            "mss_score": mss_result.score,
            "sensitivity_classification": mss_result.band_label,
            "mss_breakdown": mss_result.components,
            "policy_action": policy_decision.action,
            "explainable_reason": policy_decision.reason,
            "eligible_for_long_term_memory": eligible_for_long_term_memory,
            "memory_eligibility_reason": eligibility_reason,
            "candidate_count_evaluated": len(candidates),
            "processing_duration_ms": duration_ms,
        }

    def analyze_text_privacy(
        self,
        db: Session,
        *,
        user: User,
        text: str,
    ) -> dict[str, Any]:
        """Run HybridDetector, MemoryAnalyzer, MSSCalculator, and PolicyEngine on provided text."""
        started = time.perf_counter()
        detections = self.detector.detect(text, include_metadata=True)
        sanitized_entities = self._sanitize_detections(detections)
        detected_categories = sorted({e["category"] for e in sanitized_entities})
        detected_types = sorted({e["entity_type"] for e in sanitized_entities})

        candidates = self.memory_analyzer.analyze(text)
        memory_category = candidates[0].category if candidates else "general_preference"
        mss_result = self.mss_calculator.calculate(memory_category, detections)
        policy_decision = self.policy_engine.evaluate(
            mss_result, detections, memory_category=memory_category
        )

        eligible = bool(
            candidates
            and policy_decision.action in {"STORE", "MASK", "ENCRYPT"}
            and memory_category != "medical_clinical"
        )
        if policy_decision.action == "DISCARD":
            eligibility_reason = "Not eligible: mandatory discard enforced."
        elif policy_decision.action == "TEMPORARY":
            eligibility_reason = "Temporary retention only; excluded from permanent long-term memory."
        elif not candidates:
            eligibility_reason = "Not eligible: transient question or non-memory utterance."
        elif eligible:
            eligibility_reason = f"Eligible under {policy_decision.action} policy controls."
        else:
            eligibility_reason = "Restricted from permanent conversational memory."

        duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return {
            "has_document": False,
            "source": "user_text",
            "detected_entity_categories": detected_categories,
            "detected_entity_types": detected_types,
            "detected_entities": sanitized_entities,
            "mss_score": mss_result.score,
            "sensitivity_classification": mss_result.band_label,
            "mss_breakdown": mss_result.components,
            "policy_action": policy_decision.action,
            "explainable_reason": policy_decision.reason,
            "eligible_for_long_term_memory": eligible,
            "memory_eligibility_reason": eligibility_reason,
            "candidate_count_evaluated": len(candidates),
            "processing_duration_ms": duration_ms,
        }

    _SUMMARY_REDACT_TYPES = {
        "PASSWORD",
        "CVV",
        "API_KEY",
        "AUTH_TOKEN",
        "PRIVATE_KEY",
        "PERSON",
        "DATE_OF_BIRTH",
        "GENDER",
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
        "IP_ADDRESS",
    }

    def summarize_document(
        self,
        db: Session,
        *,
        user: User,
        document_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve strictly masked/redacted document excerpts; never sends unredacted PII/secrets to LLM."""
        if document_id:
            docs = [DocumentService.get_authorized_document(db, user, document_id)]
        else:
            docs = (
                db.query(HealthcareDocument)
                .filter(HealthcareDocument.user_id == user.id)
                .order_by(HealthcareDocument.created_at.desc())
                .limit(5)
                .all()
            )

        results: list[dict[str, Any]] = []
        for doc in docs:
            text = DocumentService.get_authorized_extracted_text(doc)
            if text:
                sensitive_spans = [
                    d for d in self.detector.detect(text) if d.get("type") in self._SUMMARY_REDACT_TYPES
                ]
                safe_excerpt = HybridDetector.mask_text(text, sensitive_spans)[:1800]
            else:
                safe_excerpt = doc.redacted_summary or ""

            results.append(
                {
                    "id": doc.id,
                    "original_filename": doc.original_filename,
                    "document_type": doc.document_type,
                    "classification_label": doc.classification_label,
                    "processing_status": doc.processing_status,
                    "redacted_summary": doc.redacted_summary,
                    "excerpt": safe_excerpt,
                }
            )
        return results
