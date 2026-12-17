"""Comprehensive sensitive data protection, AES-256-GCM encryption, masking, and isolation tests."""

from __future__ import annotations

import logging
from io import BytesIO
from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from backend.agent.llm_service import LLMResponse, LLMService
from backend.audit.audit_logger import SensitiveDataLogFilter
from backend.database.models import DocumentEntityAnalysis, HealthcareDocument, Memory, User
from backend.detection.detector import HybridDetector
from backend.healthcare.ocr_service import ExtractionResult, OCRService
from backend.memory.memory_manager import MemoryManager
from backend.memory.retrieval_manager import PrivacyAwareRetrievalManager
from backend.privacy.encryption import EncryptionDecryptionError, EncryptionManager


def _build_pdf(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _build_png() -> bytes:
    buf = BytesIO()
    img = Image.new("RGB", (120, 60), color="white")
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_masking_rules_exact_formats():
    detector = HybridDetector()
    sample = (
        "Patient Name: Ananya Rao\n"
        "Email: ananya.rao@example.com\n"
        "Phone: 9000012345\n"
        "Policy Number: MG-TEST-2026-01482\n"
        "Address: 12 Sample Residency, Hyderabad"
    )
    detections = detector.detect(sample, include_metadata=True)
    masked = HybridDetector.mask_text(sample, detections)

    assert "[PERSON]" in masked
    assert "Ananya Rao" not in masked
    assert "[EMAIL]" in masked
    assert "ananya.rao@example.com" not in masked
    assert "XXXXXX2345" in masked
    assert "9000012345" not in masked
    assert "MG-TEST-****" in masked
    assert "MG-TEST-2026-01482" not in masked
    assert "[ADDRESS]" in masked
    assert "12 Sample Residency, Hyderabad" not in masked


def test_aes256_gcm_roundtrip_and_tamper_detection():
    enc = EncryptionManager()
    assert enc.encryption_metadata()["algorithm"] == "AES-256-GCM"

    secret_text = "Patient ID: MRN-554433; Diagnosis: Type 2 Diabetes"
    cipher = enc.encrypt(secret_text)
    assert cipher.startswith("aes256gcm:v1:")
    assert secret_text not in cipher
    assert enc.decrypt(cipher) == secret_text

    # Tampered ciphertext / invalid authentication tag must fail safely
    tampered = cipher[:-4] + ("AAAA" if not cipher.endswith("AAAA") else "BBBB")
    with pytest.raises(EncryptionDecryptionError):
        enc.decrypt(tampered)

    # Byte encryption for document storage at rest
    raw_pdf = b"%PDF-1.4 synthetic payload"
    enc_bytes = enc.encrypt_bytes(raw_pdf)
    assert enc_bytes.startswith(b"MGENC1:")
    assert raw_pdf not in enc_bytes
    assert enc.decrypt_bytes(enc_bytes) == raw_pdf


def test_document_upload_protection_mask_encrypt_discard_and_isolation(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    captured_prompts = []

    async def fake_generate(self, messages, context_snapshot=None):
        captured_prompts.append(messages)
        return LLMResponse(
            content="Summary prepared without exposing protected values.",
            model="gpt-4o-mini-test",
            provider="openai_compatible",
            is_dev_mode=False,
        )

    monkeypatch.setattr(LLMService, "generate", fake_generate)

    patient_login = client.post(
        "/api/auth/login",
        json={"email": "patient.demo@memoryguard-synthetic.example", "password": "Patient@12345"},
    )
    p_headers = {"Authorization": f"Bearer {patient_login.json()['access_token']}"}

    admin_login = client.post(
        "/api/auth/login",
        json={"email": "admin.demo@memoryguard-synthetic.example", "password": "Admin@12345"},
    )
    a_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    raw_doc_text = (
        "PATIENT MEDICAL & INSURANCE RECORD\n"
        "Patient Name: Ananya Rao\n"
        "Email: ananya.rao@example.com\n"
        "Phone: 9000012345\n"
        "Address: 12 Sample Residency, Hyderabad\n"
        "Patient ID: MRN-887766\n"
        "Policy Number: MG-TEST-2026-01482\n"
        "Diagnosis: Seasonal allergic rhinitis\n"
        "Password: SecretDocPassword99!\n"
        "API Key: sk-live-secret-9988776655443322"
    )
    upload = client.post(
        "/api/documents/upload",
        headers=p_headers,
        files={"file": ("ananya_report.pdf", _build_pdf(raw_doc_text), "application/pdf")},
        data={"document_type": "medical_report"},
    )
    assert upload.status_code == 201
    doc_info = upload.json()
    doc_id = doc_info["id"]

    # Check document entity analyses and privacy dashboard telemetry
    doc_analysis = client.get(f"/api/documents/{doc_id}/analysis", headers=p_headers)
    assert doc_analysis.status_code == 200
    a_body = doc_analysis.json()
    ent_types = {e["entity_type"]: e["policy_action"] for e in a_body["entity_analyses"]}
    assert ent_types.get("PERSON") == "STORE"
    assert ent_types.get("EMAIL") == "MASK"
    assert ent_types.get("PHONE_NUMBER") == "MASK"
    assert ent_types.get("ADDRESS") == "MASK"
    assert ent_types.get("MEDICAL_RECORD_ID") == "ENCRYPT"
    assert ent_types.get("INSURANCE_POLICY_NUMBER") == "ENCRYPT"
    assert ent_types.get("DIAGNOSIS_CLINICAL") == "ENCRYPT"
    assert ent_types.get("PASSWORD") == "DISCARD"
    assert ent_types.get("API_KEY") == "DISCARD"

    # Zero plaintext sensitive values (email/phone/address/IDs/secrets) in redacted preview or entity analysis response
    serialized_analysis = str(a_body)
    for sensitive in (
        "ananya.rao@example.com",
        "9000012345",
        "12 Sample Residency, Hyderabad",
        "MRN-887766",
        "MG-TEST-2026-01482",
        "SecretDocPassword99!",
        "sk-live-secret-9988776655443322",
    ):
        assert sensitive not in serialized_analysis

    # Original file is encrypted at rest on disk AND previewable cleanly by owner
    doc_row = db_session.query(HealthcareDocument).filter(HealthcareDocument.id == doc_id).first()
    assert doc_row is not None
    disk_bytes = Path(doc_row.storage_path).read_bytes()
    assert disk_bytes.startswith(b"MGENC1:")
    assert b"Ananya Rao" not in disk_bytes

    owner_preview = client.get(f"/api/documents/{doc_id}/preview", headers=p_headers)
    assert owner_preview.status_code == 200
    assert owner_preview.content.startswith(b"%PDF")

    # Cross-user document access blocked
    assert client.get(f"/api/documents/{doc_id}/preview", headers=a_headers).status_code == 403
    assert client.get(f"/api/documents/{doc_id}/analysis", headers=a_headers).status_code == 403

    # Verify DB memories contain NO plaintext sensitive values and discarded credentials are completely absent
    patient = db_session.query(User).filter(User.email == "patient.demo@memoryguard-synthetic.example").first()
    memories = db_session.query(Memory).filter(Memory.user_id == patient.id).all()
    assert len(memories) >= 3
    db_plain_blob = " ".join((m.content or "") + " " + (m.safe_summary or "") for m in memories)
    db_full_blob = db_plain_blob + " " + " ".join((m.encrypted_payload or "") for m in memories)
    for sensitive in (
        "ananya.rao@example.com",
        "9000012345",
        "12 Sample Residency, Hyderabad",
        "MRN-887766",
        "MG-TEST-2026-01482",
        "SecretDocPassword99!",
        "sk-live-secret-9988776655443322",
    ):
        assert sensitive not in db_plain_blob
    assert "SecretDocPassword99!" not in db_full_blob
    assert "sk-live-secret-9988776655443322" not in db_full_blob

    # Authorized selective decryption works ONLY for owner
    retriever = PrivacyAwareRetrievalManager()
    enc_mem = next(m for m in memories if m.is_encrypted)
    assert enc_mem.encryption_alg == "AES-256-GCM"
    admin = db_session.query(User).filter(User.email == "admin.demo@memoryguard-synthetic.example").first()
    assert retriever.decrypt_authorized_memory(db_session, authenticated_user_id=admin.id, memory_id=enc_mem.memory_id) is None
    decrypted = retriever.decrypt_authorized_memory(
        db_session, authenticated_user_id=patient.id, memory_id=enc_mem.memory_id
    )
    assert decrypted is not None

    # Asking AI assistant to summarize document MUST NOT send unredacted PII/secrets to LLM
    chat_resp = client.post(
        "/api/chat",
        headers=p_headers,
        json={"message": "Summarize my uploaded medical report.", "document_id": doc_id},
    )
    assert chat_resp.status_code == 200
    llm_prompt_blob = "\n".join(m["content"] for m in captured_prompts[-1])
    for sensitive in (
        "ananya.rao@example.com",
        "9000012345",
        "MRN-887766",
        "MG-TEST-2026-01482",
        "SecretDocPassword99!",
    ):
        assert sensitive not in llm_prompt_blob

    # Privacy dashboard aggregates real DB metrics without raw values
    dash_resp = client.get("/api/privacy/dashboard", headers=p_headers)
    assert dash_resp.status_code == 200
    dash = dash_resp.json()
    assert dash["metrics"]["total_documents_processed"] >= 1
    assert dash["metrics"]["entities_masked"] >= 2
    assert dash["metrics"]["entities_encrypted"] >= 2
    assert dash["metrics"]["entities_discarded"] >= 2
    assert len(dash["document_privacy_analysis"]) >= 5
    assert "MRN-887766" not in str(dash)


def test_ocr_image_protection_pipeline(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    def fake_extract(self, raw_bytes: bytes, mime_type: str, filename: str = "image.png"):
        return ExtractionResult(
            text="Patient Name: Riya Verma\nPhone: 9888877777\nBlood Group: O+\nPassword: ImageSecret99",
            method="tesseract_ocr",
            ocr_used=True,
            warnings=[],
        )

    monkeypatch.setattr(OCRService, "extract_text_from_bytes", fake_extract)
    patient_login = client.post(
        "/api/auth/login",
        json={"email": "patient.demo@memoryguard-synthetic.example", "password": "Patient@12345"},
    )
    headers = {"Authorization": f"Bearer {patient_login.json()['access_token']}"}

    res = client.post(
        "/api/documents/upload",
        headers=headers,
        files={"file": ("scan_report.png", _build_png(), "image/png")},
        data={"document_type": "scan_report"},
    )
    assert res.status_code == 201
    data = res.json()
    assert data["extraction_method"] == "tesseract_ocr"
    assert "Riya Verma" in (data["redacted_summary"] or "")
    assert "XXXXXX7777" in (data["redacted_summary"] or "")
    assert "ImageSecret99" not in (data["redacted_summary"] or "")


def test_false_positives_false_negatives_and_log_scrubbing():
    detector = HybridDetector()

    # False positive guard: general preference + benign numeric prose shouldn't be misclassified as phone/card/credential
    benign = "I prefer detailed explanations and Java programming with 24 hours response SLA."
    benign_dets = detector.detect(benign, include_metadata=True)
    benign_types = {d["type"] for d in benign_dets}
    assert not (benign_types & {"PHONE_NUMBER", "PAYMENT_CARD", "PASSWORD", "API_KEY", "MEDICAL_RECORD_ID", "PERSON"})

    # False negative guard: combined insurance/clinical/financial entities all caught
    rich = (
        "Claim ID: CLM-2026-9910\n"
        "DOB: 14/05/1992\n"
        "Gender: Female\n"
        "MRI findings: Mild disc bulge at L4-L5\n"
        "CVV: 842"
    )
    rich_types = {d["type"] for d in detector.detect(rich, include_metadata=True)}
    assert {"CLAIM_ID", "DATE_OF_BIRTH", "GENDER", "SCAN_FINDING", "CVV"} <= rich_types

    # SensitiveDataLogFilter scrubs secrets/PII from logs
    flt = SensitiveDataLogFilter()
    record = logging.LogRecord(
        name="memoryguard.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Failed for email secret.user@example.com phone 9000012345 key sk-1234567890abcdef",
        args=(),
        exc_info=None,
    )
    flt.filter(record)
    assert "secret.user@example.com" not in record.msg
    assert "9000012345" not in record.msg
    assert "sk-1234567890abcdef" not in record.msg


def test_multi_clause_chat_splits_name_password_location_and_college(db_session: Session):
    patient = db_session.query(User).filter(User.role == "patient").first()
    assert patient is not None

    msg = (
        "My name is swapna and password is 23456hoiuj and I live in hyderabad "
        "and my college is cvr college of Engineering"
    )
    manager = MemoryManager()
    outcomes = manager.analyze_and_store_conversation(db_session, user_id=patient.id, user_message=msg)
    actions = {o["decision"]["action"] for o in outcomes}
    assert "DISCARD" in actions
    assert "STORE" in actions

    recall = PrivacyAwareRetrievalManager().retrieve_memories(
        db_session,
        authenticated_user_id=patient.id,
        query="what do you remmebr about me",
    )
    recalled_blob = "\n".join(m["content"] for m in recall["memories"])
    assert "hyderabad" in recalled_blob.lower()
    assert "cvr college of engineering" in recalled_blob.lower()
    assert "swapna" in recalled_blob.lower()
    assert "23456hoiuj" not in recalled_blob

