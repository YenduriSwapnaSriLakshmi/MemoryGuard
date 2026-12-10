"""Configurable Privacy Policy Engine enforcing STORE, MASK, ENCRYPT, TEMPORARY, and DISCARD."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from backend.config import get_settings
from backend.privacy.mss import MSSResult

VALID_ACTIONS = {"STORE", "MASK", "ENCRYPT", "TEMPORARY", "DISCARD"}


@dataclass
class PolicyDecision:
    """Explainable privacy policy decision."""

    action: str
    reason: str
    score: float
    classification: str
    encrypted: bool
    masked: bool
    temporary: bool
    discarded: bool
    policy_key: str
    ttl_days: int | None = None
    ttl_hours: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "reason": self.reason,
            "score": self.score,
            "classification": self.classification,
            "encrypted": self.encrypted,
            "masked": self.masked,
            "temporary": self.temporary,
            "discarded": self.discarded,
            "policy_key": self.policy_key,
            "ttl_days": self.ttl_days,
            "ttl_hours": self.ttl_hours,
        }


class PrivacyPolicyEngine:
    """Evaluates MSS results and detected entities against JSON-configured privacy rules."""

    def __init__(self, policy_path: Path | None = None) -> None:
        self.policy_path = policy_path or get_settings().policy_file_path
        self.config = self._load_config()

    def _load_config(self) -> dict[str, Any]:
        path = self.policy_path
        if not path.exists():
            fallback = Path(__file__).resolve().parent / "policies.json"
            if fallback.exists():
                path = fallback
            else:
                raise FileNotFoundError(f"Privacy policy config not found at {self.policy_path}")
        return json.loads(path.read_text(encoding="utf-8"))

    def reload(self) -> None:
        """Reload policy rules from disk without restarting or modifying code."""
        self.config = self._load_config()

    def evaluate(
        self,
        mss_result: MSSResult,
        detections: Sequence[dict[str, Any]],
        memory_category: str = "general_preference",
    ) -> PolicyDecision:
        """Determine the mandatory or configured privacy policy action."""
        mandatory_types = set(self.config.get("mandatory_discard_entity_types", []))
        mandatory_cats = set(self.config.get("mandatory_discard_categories", []))
        detected_types = {str(d.get("type", "")) for d in detections}
        detected_cats = {str(d.get("sensitivity_category", "")) for d in detections}

        # Mandatory discard rule cannot be bypassed by any band or override
        if (
            mss_result.is_mandatory_discard
            or (detected_types & mandatory_types)
            or (detected_cats & mandatory_cats)
            or memory_category in mandatory_cats
        ):
            return PolicyDecision(
                action="DISCARD",
                reason="Mandatory discard enforced for passwords, API keys, CVVs, or authentication tokens.",
                score=mss_result.score,
                classification=mss_result.classification,
                encrypted=False,
                masked=False,
                temporary=False,
                discarded=True,
                policy_key="mandatory_credential_discard",
                ttl_days=0,
            )

        overrides: dict[str, str] = self.config.get("entity_action_overrides", {})
        strictness = {"DISCARD": 5, "ENCRYPT": 4, "TEMPORARY": 3, "MASK": 2, "STORE": 1}
        chosen_override: tuple[str, str] | None = None
        for ent_type in sorted(detected_types):
            override_action = overrides.get(ent_type)
            if override_action in VALID_ACTIONS:
                if chosen_override is None or strictness[override_action] > strictness[chosen_override[0]]:
                    chosen_override = (override_action, ent_type)

        healthcare_rules = self.config.get("healthcare_rules", {})
        temp_hours = int(
            healthcare_rules.get("temporary_retention_hours", get_settings().temporary_memory_ttl_hours)
        )

        score = float(mss_result.score)
        matched_band = None
        for band in self.config.get("score_bands", []):
            if float(band["min_score"]) <= score <= float(band["max_score"]):
                matched_band = band
                break

        if matched_band is None:
            matched_band = {
                "policy_key": "critical_sensitivity" if score >= 9.0 else "highly_sensitive",
                "name": "Critical" if score >= 9.0 else "Highly sensitive",
                "default_action": "DISCARD" if score >= 9.0 else "ENCRYPT",
                "reason": "Fallback policy band applied.",
                "ttl_days": 30,
            }

        action = str(matched_band["default_action"])
        reason = str(matched_band["reason"])
        policy_key = str(matched_band["policy_key"])
        ttl_days = int(matched_band.get("ttl_days", 30))
        ttl_hours: int | None = None

        if chosen_override is not None:
            override_act, ent_type = chosen_override
            if strictness[override_act] >= strictness.get(action, 1) or action in {"STORE", "MASK"}:
                action = override_act
                policy_key = f"override_{ent_type.lower()}"
                if action == "DISCARD":
                    reason = f"Policy rule discards critical {ent_type} identifier from AI memory."
                elif action == "TEMPORARY":
                    reason = f"Healthcare policy applies temporary retention for {ent_type}."
                    ttl_hours = temp_hours
                    ttl_days = None
                elif action == "ENCRYPT":
                    reason = f"Highly sensitive {ent_type} data encrypted via AES-256-GCM before retention."
                elif action == "MASK":
                    reason = f"Sensitive {ent_type} value masked/redacted before storing in AI memory."

        # Clinical memories without explicit clinical entity stay encrypted or temporary, never raw plaintext
        if (
            memory_category in {"medical_clinical", "insurance_information"}
            and not healthcare_rules.get("retain_clinical_details_permanently", False)
            and action == "STORE"
        ):
            action = "ENCRYPT"
            ttl_hours = temp_hours
            ttl_days = None
            reason = "Clinical/insurance context protected via encryption with bounded retention."
            policy_key = "healthcare_encrypted_retention"

        if action == "TEMPORARY" and ttl_hours is None:
            ttl_hours = temp_hours
            ttl_days = None

        return PolicyDecision(
            action=action,
            reason=reason,
            score=score,
            classification=mss_result.classification,
            encrypted=action == "ENCRYPT" or (action == "TEMPORARY" and score >= 5.0),
            masked=action == "MASK",
            temporary=action == "TEMPORARY",
            discarded=action == "DISCARD",
            policy_key=policy_key,
            ttl_days=ttl_days,
            ttl_hours=ttl_hours,
        )
