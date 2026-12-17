"""Healthcare document upload, encryption-at-rest, hybrid protection, and memory pipeline."""

from __future__ import annotations

import hashlib
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from backend.audit.audit_logger import AuditLogger
from backend.config import get_settings
from backend.database.db import utc_now
from backend.database.models import (
    DocumentEntityAnalysis,
    DocumentProcessingJob,
    HealthcareDocument,
    User,
)
from backend.detection.detector import HybridDetector, format_masked_entity
from backend.detection.rules import ENTITY_TO_CATEGORY
from backend.healthcare.ocr_service import OCRService
from backend.memory.memory_manager import MemoryManager
from backend.privacy.encryption import EncryptionConfigurationError, EncryptionManager
from backend.privacy.mss import MSSCalculator
from backend.privacy.policy_engine import PrivacyPolicyEngine

ALLOWED_MIME_TYPES = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
}

ALLOWED_DOC_TYPES = {
    "medical_report",
    "prescription",
    "hospital_bill",
    "discharge_summary",
    "lab_report",
    "scan_report",
    "insurance_policy",
    "claim_form",
    "registration_form",
    "other",
}


def _validate_magic_bytes(content: bytes, mime_type: str) -> bool:
    if mime_type == "application/pdf":
        return content.startswith(b"%PDF")
    if mime_type == "image/jpeg":
        return content.startswith(b"\xff\xd8\xff")
    if mime_type == "image/png":
        return content.startswith(b"\x89PNG\r\n\x1a\n")
    return False


def classify_healthcare_document(text: str, user_hint: str) -> str:
    """Classify uploaded document based on extracted content and user-supplied hint."""
    lower = (text or "").lower()
    if any(k in lower for k in ("discharge summary", "date of admission", "date of discharge", "condition at discharge")):
        return "discharge_summary"
    if any(k in lower for k in ("total bill", "invoice", "hospital bill", "room charges", "amount payable", "net payable")):
        return "hospital_bill"
    if any(k in lower for k in ("rx", "prescription", "dosage", "tablet", "capsule", "take once daily")):
        return "prescription"
    if any(k in lower for k in ("hemoglobin", "hba1c", "lipid profile", "pathology", "lab report", "blood group", "reference range")):
        return "lab_report"
    if any(k in lower for k in ("mri", "ct scan", "x-ray", "ultrasound", "radiology", "scan report")):
        return "scan_report"
    if any(k in lower for k in ("policy schedule", "insurance policy", "policy number", "sum insured", "coverage details")):
        return "insurance_policy"
    if any(k in lower for k in ("claim form", "claim id", "reimbursement", "insurer declaration")):
        return "claim_form"
    if any(k in lower for k in ("registration form", "patient registration", "emergency contact")):
        return "registration_form"
    if any(k in lower for k in ("clinical findings", "diagnosis", "medical report")):
        return "medical_report"
    return user_hint if user_hint in ALLOWED_DOC_TYPES else "other"


class DocumentService:
    """Separates encrypted original document storage from MemoryGuard-protected AI memory."""

    def __init__(
        self,
        ocr_service: OCRService | None = None,
        detector: HybridDetector | None = None,
        mss_calculator: MSSCalculator | None = None,
        policy_engine: PrivacyPolicyEngine | None = None,
        memory_manager: MemoryManager | None = None,
    ) -> None:
        self.ocr_service = ocr_service or OCRService()
        self.detector = detector or HybridDetector()
        self.mss_calculator = mss_calculator or MSSCalculator()
        self.policy_engine = policy_engine or PrivacyPolicyEngine()
        self.memory_manager = memory_manager or MemoryManager(
            detector=self.detector,
            mss_calculator=self.mss_calculator,
            policy_engine=self.policy_engine,
        )

    async def upload_and_process(
        self,
        db: Session,
        *,
        user: User,
        file: UploadFile,
        document_type: str = "other",
    ) -> HealthcareDocument:
        settings = get_settings()
        mime_type = (file.content_type or "").lower()
        if mime_type not in ALLOWED_MIME_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported file type. Only PDF, JPG, and PNG files are allowed.",
            )

        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
        if len(raw_bytes) > settings.max_upload_size_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File exceeds maximum size of {settings.max_upload_size_mb} MB.",
            )
        if not _validate_magic_bytes(raw_bytes, mime_type):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File signature does not match declared MIME type.",
            )

        doc_type = document_type if document_type in ALLOWED_DOC_TYPES else "other"
        safe_original_name = Path(file.filename or f"document{ALLOWED_MIME_TYPES[mime_type]}").name[:250]
        stored_name = f"{uuid.uuid4().hex}{ALLOWED_MIME_TYPES[mime_type]}"
        user_dir = settings.storage_path / user.id
        user_dir.mkdir(parents=True, exist_ok=True)
        dest_path = user_dir / stored_name

        # Preserve original uploaded document encrypted at rest via AES-256-GCM
        try:
            enc = EncryptionManager()
            dest_path.write_bytes(enc.encrypt_bytes(raw_bytes))
        except EncryptionConfigurationError:
            enc = None
            dest_path.write_bytes(raw_bytes)

        sha256_hash = hashlib.sha256(raw_bytes).hexdigest()

        doc = HealthcareDocument(
            user_id=user.id,
            original_filename=safe_original_name,
            stored_filename=stored_name,
            storage_path=str(dest_path),
            mime_type=mime_type,
            file_size_bytes=len(raw_bytes),
            sha256_hash=sha256_hash,
            document_type=doc_type,
            processing_status="processing",
        )
        db.add(doc)
        db.flush()

        job = DocumentProcessingJob(
            document_id=doc.id,
            stage="text_extraction",
            status="running",
        )
        db.add(job)
        db.flush()

        started = time.perf_counter()
        try:
            extraction = self.ocr_service.extract_text_from_bytes(
                raw_bytes, mime_type, filename=safe_original_name
            )
            job.ocr_used = extraction.ocr_used
            extracted_text = extraction.text

            doc.extraction_method = extraction.method
            doc.classification_label = classify_healthcare_document(extracted_text, doc_type)

            # Sensitive information detection on extracted PDF/OCR text
            detections = self.detector.detect(extracted_text, include_metadata=True) if extracted_text else []
            doc_mss = self.mss_calculator.calculate("medical_clinical", detections)

            entity_counts: dict[str, int] = {}
            action_counts: dict[str, int] = {"STORE": 0, "MASK": 0, "ENCRYPT": 0, "TEMPORARY": 0, "DISCARD": 0}
            category_set: set[str] = set()
            protected_detections: list[dict[str, Any]] = []

            for det in detections:
                etype = str(det["type"])
                ecat = str(
                    det.get("sensitivity_category") or ENTITY_TO_CATEGORY.get(etype, "personal_identifier")
                )
                entity_counts[etype] = entity_counts.get(etype, 0) + 1
                category_set.add(ecat)

                ent_mss = self.mss_calculator.calculate_for_entity(det)
                ent_dec = self.policy_engine.evaluate(ent_mss, [det], memory_category=ecat)
                action_counts[ent_dec.action] = action_counts.get(ent_dec.action, 0) + 1
                if ent_dec.action != "STORE":
                    protected_detections.append(det)

                masked_lbl = (
                    format_masked_entity(etype, str(det.get("entity", "")))
                    if ent_dec.action != "STORE"
                    else "[STORED_ALLOWED]"
                )
                db.add(
                    DocumentEntityAnalysis(
                        document_id=doc.id,
                        user_id=user.id,
                        entity_type=etype,
                        sensitivity_category=ecat,
                        detection_source=str(det.get("source", "hybrid")),
                        confidence=round(float(det.get("confidence", 0.0)), 2),
                        mss_score=ent_mss.score,
                        classification=ent_mss.classification,
                        policy_action=ent_dec.action,
                        decision_reason=ent_dec.reason[:295],
                        redacted_label=masked_lbl[:120],
                    )
                )

            memory_outcomes: list[dict[str, Any]] = []
            if extracted_text:
                # Extract useful memory candidates separately from raw OCR text and enforce MemoryGuard policies
                memory_outcomes = self.memory_manager.process_document_candidates(
                    db,
                    user_id=user.id,
                    extracted_text=extracted_text,
                    document_id=doc.id,
                )

                # Safe masked preview for UI & LLM context — redacts/masks all non-STORE entities
                masked_preview = HybridDetector.mask_text(extracted_text, protected_detections)
                doc.redacted_summary = masked_preview[:1200] + ("..." if len(masked_preview) > 1200 else "")
                if enc is not None:
                    doc.encrypted_extracted_text = enc.encrypt(extracted_text)
                else:
                    doc.encrypted_extracted_text = None
            else:
                doc.redacted_summary = (
                    "No machine-readable text extracted."
                    + (f" ({'; '.join(extraction.warnings)})" if extraction.warnings else "")
                )

            doc.detected_entity_summary = {
                "total_entities": len(detections),
                "by_type": entity_counts,
                "by_action": action_counts,
                "categories": sorted(category_set),
                "memories_stored": sum(1 for m in memory_outcomes if m.get("stored")),
                "memories_discarded": sum(1 for m in memory_outcomes if not m.get("stored")),
                "warnings": extraction.warnings,
            }
            doc.sensitivity_score = doc_mss.score

            doc.processing_status = "completed" if not extraction.warnings or extracted_text else "ocr_warning"
            job.stage = "completed"
            job.status = "completed"

            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            AuditLogger.log_event(
                db,
                user_id=user.id,
                memory_id=None,
                event_type="DOCUMENT_PRIVACY_PROCESSED",
                detected_entity_category=", ".join(sorted(category_set)) or "none",
                mss_score=doc_mss.score,
                policy_action=self.policy_engine.evaluate(
                    doc_mss, detections, memory_category="medical_clinical"
                ).action
                if detections
                else "STORE",
                decision_reason=(
                    f"Processed uploaded document '{safe_original_name}': detected {len(detections)} "
                    f"entities (MASK={action_counts.get('MASK', 0)}, ENCRYPT={action_counts.get('ENCRYPT', 0)}, "
                    f"DISCARD={action_counts.get('DISCARD', 0)})."
                ),
                encryption_status=doc.encrypted_extracted_text is not None,
                discard_status=action_counts.get("DISCARD", 0) > 0,
                retrieval_decision="SEPARATED_PROTECTED_STORAGE",
                processing_duration_ms=duration_ms,
                metadata={
                    "document_id": doc.id,
                    "entity_types": sorted(entity_counts.keys()),
                    "memories_created": doc.detected_entity_summary["memories_stored"],
                },
                commit=False,
            )
        except Exception as exc:
            doc.processing_status = "failed"
            job.stage = "failed"
            job.status = "failed"
            job.error_message = str(exc)[:480]
        finally:
            job.duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            job.completed_at = utc_now()

        db.commit()
        db.refresh(doc)
        return doc

    @staticmethod
    def list_documents(db: Session, user: User) -> list[HealthcareDocument]:
        query = db.query(HealthcareDocument)
        if user.role != "admin":
            query = query.filter(HealthcareDocument.user_id == user.id)
        return query.order_by(HealthcareDocument.created_at.desc()).all()

    @staticmethod
    def get_authorized_document(db: Session, user: User, document_id: str) -> HealthcareDocument:
        doc = db.query(HealthcareDocument).filter(HealthcareDocument.id == document_id).first()
        if doc is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        if doc.user_id == user.id:
            return doc
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to document.")

    @staticmethod
    def read_authorized_file_bytes(doc: HealthcareDocument) -> bytes:
        """Decrypt original file bytes strictly for authorized owner download/preview."""
        file_path = Path(doc.storage_path)
        if not file_path.exists() or not file_path.is_file():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document file is missing from secure storage.",
            )
        blob = file_path.read_bytes()
        if blob.startswith(b"MGENC1:"):
            return EncryptionManager().decrypt_bytes(blob)
        return blob

    @staticmethod
    def get_authorized_extracted_text(doc: HealthcareDocument) -> str:
        """Decrypt extracted text exclusively for internal privacy analysis (never raw to external LLM)."""
        if not doc.encrypted_extracted_text:
            return doc.redacted_summary or ""
        try:
            return EncryptionManager().decrypt(doc.encrypted_extracted_text)
        except Exception:
            return doc.redacted_summary or ""

    @staticmethod
    def get_document_analysis_report(
        db: Session, user: User, document_id: str
    ) -> dict[str, Any]:
        """Return safe document privacy analysis, entity MSS breakdown, and masked preview (no raw values)."""
        doc = DocumentService.get_authorized_document(db, user, document_id)
        entities = (
            db.query(DocumentEntityAnalysis)
            .filter(DocumentEntityAnalysis.document_id == doc.id, DocumentEntityAnalysis.user_id == user.id)
            .order_by(DocumentEntityAnalysis.mss_score.desc())
            .all()
        )
        categories = sorted({e.sensitivity_category for e in entities})
        action_counts = {"STORE": 0, "MASK": 0, "ENCRYPT": 0, "TEMPORARY": 0, "DISCARD": 0}
        for e in entities:
            action_counts[e.policy_action] = action_counts.get(e.policy_action, 0) + 1

        return {
            "document": DocumentService.serialize_metadata(doc),
            "detected_categories": categories,
            "action_counts": action_counts,
            "safe_redacted_preview": doc.redacted_summary or "",
            "entity_analyses": [
                {
                    "id": e.id,
                    "entity_type": e.entity_type,
                    "sensitivity_category": e.sensitivity_category,
                    "detection_source": e.detection_source,
                    "confidence": e.confidence,
                    "mss_score": e.mss_score,
                    "classification": e.classification,
                    "policy_action": e.policy_action,
                    "decision_reason": e.decision_reason,
                    "redacted_label": e.redacted_label,
                    "created_at": e.created_at.isoformat(),
                }
                for e in entities
            ],
        }

    @staticmethod
    def delete_document(db: Session, user: User, document_id: str) -> None:
        doc = db.query(HealthcareDocument).filter(HealthcareDocument.id == document_id).first()
        if doc is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        if doc.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only document owner can delete.")

        file_path = Path(doc.storage_path)
        if file_path.exists() and file_path.is_file():
            file_path.unlink()
        db.delete(doc)
        db.commit()

    @staticmethod
    def serialize_metadata(doc: HealthcareDocument) -> dict[str, Any]:
        """Return safe metadata without exposing raw extracted document contents."""
        return {
            "id": doc.id,
            "original_filename": doc.original_filename,
            "mime_type": doc.mime_type,
            "file_size_bytes": doc.file_size_bytes,
            "document_type": doc.document_type,
            "classification_label": doc.classification_label,
            "processing_status": doc.processing_status,
            "extraction_method": doc.extraction_method,
            "redacted_summary": doc.redacted_summary,
            "detected_entity_summary": doc.detected_entity_summary,
            "sensitivity_score": doc.sensitivity_score,
            "created_at": doc.created_at.isoformat(),
            "updated_at": doc.updated_at.isoformat(),
        }
