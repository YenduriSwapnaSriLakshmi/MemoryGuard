"""Stage 3 verification tests: Dashboard, PDF Document Extraction, PHI Redaction, Preview, and Ownership Isolation."""

from __future__ import annotations

import fitz
from fastapi.testclient import TestClient


def _build_synthetic_pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def test_dashboard_and_documents_workflow(client: TestClient):
    patient_login = client.post(
        "/api/auth/login",
        json={"email": "patient.demo@memoryguard-synthetic.example", "password": "Patient@12345"},
    )
    patient_headers = {"Authorization": f"Bearer {patient_login.json()['access_token']}"}

    admin_login = client.post(
        "/api/auth/login",
        json={"email": "admin.demo@memoryguard-synthetic.example", "password": "Admin@12345"},
    )
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    # 1. Dashboard loads real DB stats
    dash = client.get("/api/dashboard", headers=patient_headers)
    assert dash.status_code == 200
    assert "stats" in dash.json()

    # 2. Upload synthetic PDF medical report -> PyMuPDF extracts text & protects PII (masks name/email/phone, encrypts MRN/diagnosis)
    pdf_bytes = _build_synthetic_pdf_bytes(
        "SYNTHETIC MEDICAL REPORT\n"
        "Patient Name: Ananya Rao\n"
        "Patient Email: synth.patient@example.com\n"
        "Phone: 9000012345\n"
        "MRN: MRN-882211\n"
        "Diagnosis: Acute viral fever inpatient observation."
    )
    upload = client.post(
        "/api/documents/upload",
        headers=patient_headers,
        files={"file": ("synthetic_report.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "medical_report"},
    )
    assert upload.status_code == 201
    doc_data = upload.json()
    assert doc_data["processing_status"] == "completed"
    assert "[PERSON]" in (doc_data["redacted_summary"] or "")
    assert "Ananya Rao" not in (doc_data["redacted_summary"] or "")
    assert "synth.patient@example.com" not in (doc_data["redacted_summary"] or "")
    assert "9000012345" not in (doc_data["redacted_summary"] or "")
    assert "XXXXXX2345" in (doc_data["redacted_summary"] or "")
    assert "MRN-882211" not in (doc_data["redacted_summary"] or "")
    assert "encrypted_extracted_text" not in doc_data

    # 3. Conversational memories contain ONLY protected records (no raw plaintext PII or full raw document copy)
    mem_list = client.get("/api/memories", headers=patient_headers)
    assert mem_list.status_code == 200
    assert mem_list.json()["total"] >= 1
    for item in mem_list.json()["items"]:
        assert "Ananya Rao" not in item["display_content"]
        assert "synth.patient@example.com" not in item["display_content"]
        assert "9000012345" not in item["display_content"]
        assert "MRN-882211" not in item["display_content"]

    # 4. Ownership isolation: another user cannot preview, analyze, or delete this document
    assert client.get(f"/api/documents/{doc_data['id']}", headers=admin_headers).status_code == 403
    assert client.get(f"/api/documents/{doc_data['id']}/analysis", headers=admin_headers).status_code == 403
    assert client.get(f"/api/documents/{doc_data['id']}/preview", headers=admin_headers).status_code == 403

    # 5. Owner can view analysis, preview original PDF, and delete
    analysis = client.get(f"/api/documents/{doc_data['id']}/analysis", headers=patient_headers)
    assert analysis.status_code == 200
    assert "Ananya Rao" not in analysis.json()["safe_redacted_preview"]
    assert client.get(f"/api/documents/{doc_data['id']}/preview", headers=patient_headers).status_code == 200
    assert client.delete(f"/api/documents/{doc_data['id']}", headers=patient_headers).status_code == 200
