"""Stage 7 End-to-End Validation Test covering the complete MemoryGuard Healthcare Document & Privacy workflow."""

from __future__ import annotations

import fitz
import pytest
from fastapi.testclient import TestClient

from backend.config import reset_settings_cache


def _make_report_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "SYNTHETIC MEDICAL REPORT\n"
        "Patient Name: E2E Synthetic Patient\n"
        "Hospital: Metro General Synthetic Hospital\n"
        "Patient Email: e2e.patient@example.com\n"
        "MRN: MRN-334455\n"
        "Diagnosis: Acute bronchitis, outpatient follow-up recommended.\n"
        "Total Consultation & Lab Charges: 6500 INR\n",
    )
    data = doc.tobytes()
    doc.close()
    return data


def test_stage7_complete_end_to_end_workflow(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LLM_DEV_MODE", "true")
    reset_settings_cache()

    # 1. Register a patient & log in
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "e2e.patient@example.com",
            "password": "PatientSecure!2026",
            "full_name": "E2E Synthetic Patient",
        },
    )
    assert reg.status_code == 201

    login = client.post(
        "/api/auth/login",
        json={"email": "e2e.patient@example.com", "password": "PatientSecure!2026"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # 2. Dashboard check
    dash = client.get("/api/dashboard", headers=headers)
    assert dash.status_code == 200

    # 3. Upload synthetic medical report & extract content
    upload = client.post(
        "/api/documents/upload",
        headers=headers,
        files={"file": ("medical_report.pdf", _make_report_pdf(), "application/pdf")},
        data={"document_type": "medical_report"},
    )
    assert upload.status_code == 201
    doc = upload.json()
    assert doc["processing_status"] == "completed"
    assert doc["detected_entity_summary"]["total_entities"] >= 2

    # 4. Ask AI assistant to summarize the report
    summary_chat = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "Please summarize my uploaded medical report."},
    )
    assert summary_chat.status_code == 200
    conv_id = summary_chat.json()["conversation_id"]
    assert "medical_report.pdf" in summary_chat.json()["message"]["content"]

    # 5. Share preference + name (MASK) + email (MASK) + MRN (ENCRYPT) + password (DISCARD)
    memory_chat = client.post(
        "/api/chat",
        headers=headers,
        json={
            "conversation_id": conv_id,
            "message": (
                "My name is E2E Patient. "
                "My favorite programming language is Java. "
                "I prefer detailed explanations. "
                "My email is e2e.private@example.com. "
                "My MRN is MRN-991122. "
                "My password is SecretE2EPassword!"
            ),
        },
    )
    assert memory_chat.status_code == 200
    decisions = memory_chat.json()["privacy_events"]["decisions"]
    assert any(d["action"] == "STORE" for d in decisions)
    assert any(d["action"] == "MASK" for d in decisions)
    assert any(d["action"] == "ENCRYPT" for d in decisions)
    assert any(d["action"] == "DISCARD" for d in decisions)

    # 6. Follow-up question retrieves ONLY authorized memories
    followup = client.post(
        "/api/chat",
        headers=headers,
        json={"conversation_id": conv_id, "message": "What do you remember about me?"},
    )
    assert followup.status_code == 200
    reply_text = followup.json()["message"]["content"]
    assert "Java" in reply_text
    assert "detailed explanations" in reply_text.lower()
    assert "e2e.private@example.com" not in reply_text
    assert "SecretE2EPassword!" not in reply_text
    assert "MRN-991122" not in reply_text

    # 7. Verify Privacy Dashboard & Audit Logs
    priv_dash = client.get("/api/privacy/dashboard", headers=headers)
    assert priv_dash.status_code == 200
    metrics = priv_dash.json()["metrics"]
    assert metrics["total_documents_processed"] >= 1
    assert metrics["entities_masked"] >= 1 or metrics["masked_memories"] >= 1
    assert metrics["encrypted_memories"] >= 1
    assert metrics["discarded_attempts"] >= 1

    audit = client.get("/api/audit-logs", headers=headers)
    assert audit.status_code == 200
    audit_blob = str(audit.json())
    assert "SecretE2EPassword!" not in audit_blob
    assert "e2e.private@example.com" not in audit_blob
    assert "MRN-991122" not in audit_blob
