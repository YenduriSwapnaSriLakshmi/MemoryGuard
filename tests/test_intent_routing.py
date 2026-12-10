"""Tests verifying intent-aware context selection, DocumentAnalysisService, and MSS chat responses."""

from __future__ import annotations

import json

import fitz
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.agent.llm_service import LLMResponse, LLMService
from backend.config import reset_settings_cache
from backend.database.models import Memory, User


def _build_synthetic_medical_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "SYNTHETIC CLINICAL LAB REPORT\n"
        "Patient Name: Aarav Sharma\n"
        "Patient Email: confidential.patient@example.com\n"
        "Phone: 987-654-3210\n"
        "MRN: MRN-554433\n"
        "Diagnosis: Seasonal allergic rhinitis, stable.\n",
    )
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _login_patient(client: TestClient) -> dict[str, str]:
    resp = client.post(
        "/api/auth/login",
        json={"email": "patient.demo@memoryguard-synthetic.example", "password": "Patient@12345"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_intent_routing_mss_document_and_privacy(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("LLM_DEV_MODE", "true")
    reset_settings_cache()
    headers = _login_patient(client)

    upload = client.post(
        "/api/documents/upload",
        headers=headers,
        files={"file": ("clinical_report.pdf", _build_synthetic_medical_pdf(), "application/pdf")},
        data={"document_type": "medical_report"},
    )
    assert upload.status_code == 201
    doc_id = upload.json()["id"]

    # 1. Asking "What is the Memory Sensitivity Score?" invokes DocumentAnalysisService & privacy engine
    mss_chat = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "What is the Memory Sensitivity Score?", "document_id": doc_id},
    )
    assert mss_chat.status_code == 200
    m_data = mss_chat.json()
    assert m_data["intent"] == "mss_analysis"
    reply = m_data["message"]["content"]

    mss_analysis = m_data["mss_analysis"]
    assert mss_analysis["has_document"] is True
    assert mss_analysis["document_id"] == doc_id
    assert "medical_clinical" in mss_analysis["detected_entity_categories"]
    assert "EMAIL" in mss_analysis["detected_entity_types"]
    assert "MEDICAL_RECORD_ID" in mss_analysis["detected_entity_types"]
    assert isinstance(mss_analysis["mss_score"], float)
    assert mss_analysis["mss_score"] >= 7.0
    assert mss_analysis["sensitivity_classification"]
    assert mss_analysis["policy_action"] in {"ENCRYPT", "TEMPORARY", "DISCARD"}
    assert mss_analysis["explainable_reason"]
    assert mss_analysis["eligible_for_long_term_memory"] is False

    assert "Detected Entity Categories" in reply
    assert "Detected Entity Types & Confidence" in reply
    assert "MSS Score" in reply
    assert "confidential.patient@example.com" not in reply
    assert "MRN-554433" not in reply
    assert "987-654-3210" not in reply
    assert "confidential.patient@example.com" not in json.dumps(mss_analysis)
    assert "MRN-554433" not in json.dumps(mss_analysis)

    # 2. Summarizing a medical report keeps non-identifying context while masking/redacting name/email/phone/MRN
    doc_chat = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "Summarize my uploaded medical report."},
    )
    assert doc_chat.status_code == 200
    d_data = doc_chat.json()
    assert d_data["intent"] == "document_summary"
    assert "clinical_report.pdf" in d_data["message"]["content"]
    assert "Aarav Sharma" not in d_data["message"]["content"]
    assert "confidential.patient@example.com" not in d_data["message"]["content"]
    assert "987-654-3210" not in d_data["message"]["content"]
    assert "MRN-554433" not in d_data["message"]["content"]

    # Stored memories from document upload must contain zero raw PII/PHI plaintext
    patient = db_session.query(User).filter(User.email == "patient.demo@memoryguard-synthetic.example").first()
    mems = db_session.query(Memory).filter(Memory.user_id == patient.id).all()
    mem_plain = " ".join(m.content for m in mems)
    assert "Aarav Sharma" not in mem_plain
    assert "confidential.patient@example.com" not in mem_plain
    assert "987-654-3210" not in mem_plain
    assert "MRN-554433" not in mem_plain


def test_mss_question_context_contains_only_mss_analysis(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    captured_contexts = []

    async def fake_generate(self, messages, context_snapshot=None):
        captured_contexts.append(context_snapshot)
        return LLMResponse(
            content="MSS analysis complete.",
            model="gpt-4o-mini-test",
            provider="openai_compatible",
            is_dev_mode=False,
        )

    monkeypatch.setattr(LLMService, "generate", fake_generate)
    headers = _login_patient(client)

    resp = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "What is the Memory Sensitivity Score?"},
    )
    assert resp.status_code == 200
    ctx = captured_contexts[0]
    assert ctx["request_type"] == "mss_analysis"
    assert "policies" not in ctx
    assert "claims" not in ctx
    assert "mss_analysis" in ctx
