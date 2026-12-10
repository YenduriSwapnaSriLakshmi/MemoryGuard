"""Seed default privacy policies and synthetic development user accounts."""

from __future__ import annotations

import json
import os
from pathlib import Path

from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database.models import PrivacyPolicyRecord, User, UserProfile
from backend.dependencies import hash_password


def seed_privacy_policies(db: Session) -> None:
    """Populate privacy_policies table from configured JSON file if empty."""
    settings = get_settings()
    policy_path = settings.policy_file_path
    if not policy_path.exists():
        fallback = Path(__file__).resolve().parent.parent / "privacy" / "policies.json"
        if fallback.exists():
            policy_path = fallback
        else:
            return

    config_data = json.loads(policy_path.read_text(encoding="utf-8"))
    for band in config_data.get("score_bands", []):
        existing = (
            db.query(PrivacyPolicyRecord)
            .filter(PrivacyPolicyRecord.policy_key == band["policy_key"])
            .first()
        )
        if existing is None:
            db.add(
                PrivacyPolicyRecord(
                    policy_key=band["policy_key"],
                    name=band["name"],
                    min_score=float(band["min_score"]),
                    max_score=float(band["max_score"]),
                    default_action=band["default_action"],
                    rules_json=band,
                    is_active=True,
                )
            )
    db.flush()


def seed_synthetic_users(db: Session) -> None:
    """Create synthetic development users when in non-production mode."""
    settings = get_settings()
    if settings.app_env == "production":
        return

    patient_password = os.getenv("SEED_PATIENT_PASSWORD", "Patient@12345")
    admin_password = os.getenv("SEED_ADMIN_PASSWORD", "Admin@12345")

    sample_accounts = [
        {
            "email": "patient.demo@memoryguard-synthetic.example",
            "password": patient_password,
            "full_name": "Aarav Sharma (Synthetic)",
            "role": "patient",
            "city": "Hyderabad",
            "state": "Telangana",
            "preferred_communication": "Detailed explanations",
        },
        {
            "email": "admin.demo@memoryguard-synthetic.example",
            "password": admin_password,
            "full_name": "Priya Nair (Synthetic Admin)",
            "role": "admin",
            "city": "Bengaluru",
            "state": "Karnataka",
            "preferred_communication": "Concise summaries",
        },
    ]

    for spec in sample_accounts:
        user = db.query(User).filter(User.email == spec["email"]).first()
        if user is None:
            user = User(
                email=spec["email"],
                password_hash=hash_password(spec["password"]),
                full_name=spec["full_name"],
                role=spec["role"],
                is_active=True,
            )
            db.add(user)
            db.flush()
            db.add(
                UserProfile(
                    user_id=user.id,
                    city=spec["city"],
                    state=spec["state"],
                    preferred_communication=spec["preferred_communication"],
                )
            )
    db.flush()


def seed_all(db: Session, include_sample_users: bool = True) -> None:
    """Run all idempotent seed routines."""
    seed_privacy_policies(db)
    if include_sample_users:
        seed_synthetic_users(db)
    db.commit()
