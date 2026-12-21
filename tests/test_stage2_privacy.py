"""Stage 2 verification tests: HybridDetector, MSS, PolicyEngine, Encryption, Memory & Retrieval Managers."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.database.db import utc_now
from backend.database.models import AuditLog, Memory, User
from backend.detection.detector import HybridDetector
from backend.memory.lifecycle import cleanup_expired_memories
from backend.memory.memory_manager import MemoryManager
from backend.memory.retrieval_manager import PrivacyAwareRetrievalManager
from backend.privacy.encryption import EncryptionManager
from backend.privacy.mss import MSSCalculator
from backend.privacy.policy_engine import PrivacyPolicyEngine


def test_hybrid_detector_merges_and_formats_entities():
    detector = HybridDetector()
    text = "My email is example@gmail.com and my password is SecretValue99."
    detections = detector.detect(text)
    types = {d["type"] for d in detections}
    assert "EMAIL" in types
    assert "PASSWORD" in types
    for d in detections:
        assert {"entity", "type", "start", "end", "confidence"} <= set(d.keys())


def test_mss_and_policy_engine_decisions():
    detector = HybridDetector()
    mss_calc = MSSCalculator()
    engine = PrivacyPolicyEngine()

    # Low sensitivity preference -> STORE
    pref_text = "My favorite programming language is Java."
    pref_det = detector.detect(pref_text, include_metadata=True)
    pref_mss = mss_calc.calculate("general_preference", pref_det)
    pref_dec = engine.evaluate(pref_mss, pref_det, "general_preference")
    assert pref_mss.score < 3.0
    assert pref_dec.action == "STORE"

    # Password -> mandatory DISCARD regardless of context
    pwd_text = "My password is abc12345"
    pwd_det = detector.detect(pwd_text, include_metadata=True)
    pwd_mss = mss_calc.calculate("general_preference", pwd_det)
    pwd_dec = engine.evaluate(pwd_mss, pwd_det, "general_preference")
    assert pwd_mss.is_mandatory_discard is True
    assert pwd_dec.action == "DISCARD"

    # Medical record identifier -> ENCRYPT
    med_text = "My MRN is MRN-774411."
    med_det = detector.detect(med_text, include_metadata=True)
    med_mss = mss_calc.calculate("medical_clinical", med_det)
    med_dec = engine.evaluate(med_mss, med_det, "medical_clinical")
    assert med_dec.action == "ENCRYPT"
    assert med_dec.encrypted is True


def test_encryption_roundtrip_and_memory_isolation(db_session: Session):
    enc = EncryptionManager()
    cipher = enc.encrypt("Sensitive patient note")
    assert cipher != "Sensitive patient note"
    assert enc.decrypt(cipher) == "Sensitive patient note"

    patient = db_session.query(User).filter(User.role == "patient").first()
    admin = db_session.query(User).filter(User.role == "admin").first()
    assert patient is not None and admin is not None

    manager = MemoryManager()
    # Store preference, communication style, location, email (masked), MRN (encrypted), and password (discarded)
    manager.analyze_and_store_conversation(
        db_session,
        user_id=patient.id,
        user_message=(
            "My favorite programming language is Java. "
            "I prefer detailed explanations. "
            "I live in Hyderabad. "
            "My email is aarav.private@gmail.com. "
            "My MRN is MRN-774411. "
            "My password is SuperSecretPassword99!"
        ),
    )

    # Password must NEVER be persisted in memories table
    all_mems = db_session.query(Memory).filter(Memory.user_id == patient.id).all()
    joined_raw = " ".join((m.content or "") + " " + (m.encrypted_payload or "") for m in all_mems)
    assert "SuperSecretPassword99!" not in joined_raw

    # Audit log must never contain raw secret or email
    audits = db_session.query(AuditLog).filter(AuditLog.user_id == patient.id).all()
    audit_blob = " ".join(a.decision_reason for a in audits)
    assert "SuperSecretPassword99!" not in audit_blob
    assert "aarav.private@gmail.com" not in audit_blob

    # Retrieval manager returns permitted memories only (not encrypted MRN, not discarded password, not unmasked email)
    retriever = PrivacyAwareRetrievalManager()
    recall = retriever.retrieve_memories(
        db_session,
        authenticated_user_id=patient.id,
        query="What do you remember about me?",
    )
    recalled_text = "\n".join(m["content"] for m in recall["memories"])
    assert "Java" in recalled_text
    assert "detailed explanations" in recalled_text.lower()
    assert "Hyderabad" in recalled_text
    assert "aarav.private@gmail.com" not in recalled_text
    assert "MRN-774411" not in recalled_text
    assert "SuperSecretPassword99!" not in recalled_text
    assert recall["withheld_count"] >= 1

    # Cross-user access blocked
    cross = retriever.retrieve_memories(
        db_session,
        authenticated_user_id=admin.id,
        requested_user_id=patient.id,
        query="What do you remember?",
    )
    assert cross["blocked"] is True
    assert cross["memories"] == []


def test_memory_expiration_and_removed_memory_endpoints(client: TestClient, db_session: Session):
    login = client.post(
        "/api/auth/login",
        json={"email": "patient.demo@memoryguard-synthetic.example", "password": "Patient@12345"},
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Removed module endpoints must return 404
    assert client.get("/api/memories", headers=headers).status_code == 404
    assert client.get("/api/privacy/dashboard", headers=headers).status_code == 404

    patient = db_session.query(User).filter(User.email == "patient.demo@memoryguard-synthetic.example").first()
    manager = MemoryManager()
    manager.analyze_and_store_conversation(
        db_session,
        user_id=patient.id,
        user_message="My MRN is MRN-998811. My favorite language is Java.",
    )

    # Dashboard & audit logs must never expose raw encrypted MRN
    dash_res = client.get("/api/dashboard", headers=headers)
    assert dash_res.status_code == 200
    assert dash_res.json()["stats"]["active_memories"] >= 2
    assert "MRN-998811" not in str(dash_res.json())

    # Force expiration of one memory and verify cleanup_expired_memories expires it
    mem = db_session.query(Memory).filter(Memory.user_id == patient.id, Memory.status == "active").first()
    mem.expires_at = utc_now() - timedelta(minutes=5)
    db_session.commit()

    cleanup = cleanup_expired_memories(db_session)
    assert cleanup["expired_count"] >= 1
    db_session.refresh(mem)
    assert mem.status == "expired"
