"""Memory Sensitivity Score (MSS) calculator.

Note: MSS is a research scoring mechanism proposed specifically for this MemoryGuard
framework and is not claimed to be an existing industry standard.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from backend.config import get_settings
from backend.detection.rules import ENTITY_TO_CATEGORY

DEFAULT_ENTITY_SCORES: dict[str, float] = {
    "PASSWORD": 10.0,
    "CVV": 10.0,
    "API_KEY": 10.0,
    "AUTH_TOKEN": 10.0,
    "PRIVATE_KEY": 10.0,
    "SSN": 9.4,
    "AADHAAR": 9.3,
    "GOV_ID": 9.2,
    "PAN": 9.0,
    "PAYMENT_CARD": 8.3,
    "BANK_ACCOUNT": 8.2,
    "MEDICAL_RECORD_ID": 8.1,
    "SCAN_FINDING": 7.8,
    "DIAGNOSIS_CLINICAL": 7.8,
    "INSURANCE_POLICY_NUMBER": 7.7,
    "HEALTHCARE_INSURANCE_ID": 7.6,
    "CLAIM_ID": 7.5,
    "PRESCRIPTION_MED": 7.4,
    "DATE_OF_BIRTH": 7.4,
    "MEDICAL_TEST_RESULT": 7.3,
    "BLOOD_GROUP": 7.2,
    "ADDRESS": 5.8,
    "PHONE_NUMBER": 5.6,
    "EMAIL": 5.4,
    "IP_ADDRESS": 4.2,
    "PERSON": 3.6,
    "GENDER": 3.4,
    "ORG": 2.0,
    "GPE": 1.9,
    "LOC": 1.9,
    "DATE": 1.5,
}

DEFAULT_CATEGORY_SCORES: dict[str, float] = {
    "general_preference": 0.5,
    "communication_preference": 0.5,
    "education_occupation": 1.0,
    "general_temporal": 1.2,
    "location_general": 1.8,
    "personal_identifier": 3.8,
    "contact_information": 5.2,
    "address": 5.5,
    "insurance_information": 7.4,
    "medical_clinical": 7.5,
    "financial": 8.0,
    "government_identifier": 9.1,
    "credential_secret": 10.0,
}

# Relative usefulness for future AI healthcare assistance (0-1); higher utility never overrides secrets
_AI_ASSISTANCE_UTILITY: dict[str, float] = {
    "general_preference": 0.9,
    "communication_preference": 0.95,
    "education_occupation": 0.7,
    "location_general": 0.7,
    "medical_clinical": 0.75,
    "insurance_information": 0.75,
    "personal_identifier": 0.35,
    "contact_information": 0.2,
    "address": 0.2,
    "financial": 0.15,
    "government_identifier": 0.0,
    "credential_secret": 0.0,
}

MANDATORY_DISCARD_TYPES = {"PASSWORD", "API_KEY", "AUTH_TOKEN", "PRIVATE_KEY", "CVV"}
MANDATORY_DISCARD_CATEGORIES = {"credential_secret"}


def _load_policy_config(config_path: Path | None = None) -> dict[str, Any]:
    path = config_path or get_settings().policy_file_path
    if not path.exists():
        fallback = Path(__file__).resolve().parent / "policies.json"
        if fallback.exists():
            path = fallback
        else:
            return {}
    return json.loads(path.read_text(encoding="utf-8"))


@dataclass
class MSSResult:
    """Explainable Memory Sensitivity Score output."""

    score: float
    band: str
    band_label: str
    classification: str
    is_mandatory_discard: bool
    components: dict[str, float] = field(default_factory=dict)
    entity_contributions: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "band": self.band,
            "band_label": self.band_label,
            "classification": self.classification,
            "is_mandatory_discard": self.is_mandatory_discard,
            "components": self.components,
            "entity_contributions": self.entity_contributions,
        }


class MSSCalculator:
    """Calculates explainable 0-10 Memory Sensitivity Score (MSS) using configurable weights."""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config if config is not None else _load_policy_config()
        weights = self.config.get("mss_weights", {})
        self.category_base = {**DEFAULT_CATEGORY_SCORES, **weights.get("category_base", {})}
        self.entity_scores = {**DEFAULT_ENTITY_SCORES, **weights.get("entity_type_scores", {})}
        self.multipliers = {
            "confidence_weight": 0.25,
            "identifiability_weight": 0.30,
            "financial_weight": 0.20,
            "medical_weight": 0.25,
            "security_weight": 0.30,
            "utility_reduction_max": 0.25,
            "co_occurrence_bonus_per_extra_entity": 0.35,
            "max_co_occurrence_bonus": 1.2,
            **weights.get("multipliers", {}),
        }
        self.mandatory_types = set(
            self.config.get("mandatory_discard_entity_types", list(MANDATORY_DISCARD_TYPES))
        )
        self.mandatory_categories = set(
            self.config.get("mandatory_discard_categories", list(MANDATORY_DISCARD_CATEGORIES))
        )

    @staticmethod
    def categorize_score(score: float) -> tuple[str, str, str]:
        if score < 3.0:
            return "low", "Low", "Low (0-2)"
        if score < 5.0:
            return "moderate", "Moderate", "Moderate (3-4)"
        if score < 7.0:
            return "sensitive", "Sensitive", "Sensitive (5-6)"
        if score < 9.0:
            return "highly_sensitive", "Highly sensitive", "Highly sensitive (7-8)"
        return "critical", "Critical", "Critical (9-10)"

    def calculate(
        self,
        memory_category: str,
        detections: Sequence[dict[str, Any]],
        required_for_assistance: bool = True,
    ) -> MSSResult:
        """Compute MSS from memory category, detected entities, confidentiality, and utility."""
        base_cat_score = float(self.category_base.get(memory_category, 1.0))

        mandatory_discard = memory_category in self.mandatory_categories
        has_gov_id = memory_category == "government_identifier"
        max_entity_score = 0.0
        identifiability_signal = 0.0
        financial_signal = 0.0
        medical_signal = 0.0
        security_signal = 0.0
        contributions: list[dict[str, Any]] = []

        for det in detections:
            ent_type = str(det.get("type", "UNKNOWN"))
            conf = max(0.0, min(1.0, float(det.get("confidence", 0.8))))
            ent_cat = str(
                det.get("sensitivity_category") or ENTITY_TO_CATEGORY.get(ent_type, "personal_identifier")
            )

            if ent_type in self.mandatory_types or ent_cat in self.mandatory_categories:
                mandatory_discard = True
            if ent_cat == "government_identifier":
                has_gov_id = True

            raw_ent_weight = float(self.entity_scores.get(ent_type, 3.0))
            weighted = round(raw_ent_weight * (0.80 + 0.20 * conf), 2)
            max_entity_score = max(max_entity_score, weighted)

            if ent_cat in {"personal_identifier", "contact_information", "address", "government_identifier"}:
                identifiability_signal = max(identifiability_signal, raw_ent_weight / 10.0)
            if ent_cat == "financial":
                financial_signal = max(financial_signal, raw_ent_weight / 10.0)
            if ent_cat in {"medical_clinical", "insurance_information"}:
                medical_signal = max(medical_signal, raw_ent_weight / 10.0)
            if ent_cat == "credential_secret":
                security_signal = 1.0

            contributions.append(
                {
                    "entity_type": ent_type,
                    "sensitivity_category": ent_cat,
                    "confidence": round(conf, 2),
                    "weighted_contribution": weighted,
                }
            )

        extra_count = max(0, len(detections) - 1)
        co_occurrence_bonus = min(
            float(self.multipliers["max_co_occurrence_bonus"]),
            extra_count * float(self.multipliers["co_occurrence_bonus_per_extra_entity"]),
        )

        domain_adjustment = (
            identifiability_signal * float(self.multipliers["identifiability_weight"])
            + financial_signal * float(self.multipliers["financial_weight"])
            + medical_signal * float(self.multipliers["medical_weight"])
            + security_signal * float(self.multipliers["security_weight"])
        )

        utility_factor = _AI_ASSISTANCE_UTILITY.get(memory_category, 0.2) if required_for_assistance else 0.0
        utility_adjustment = round(utility_factor * float(self.multipliers.get("utility_reduction_max", 0.25)), 2)

        if mandatory_discard:
            final_score = 10.0
        else:
            primary_signal = max(base_cat_score, max_entity_score)
            computed = primary_signal + co_occurrence_bonus + domain_adjustment - utility_adjustment
            # Only critical credentials or government IDs enter the 9.0-10.0 discard band by default
            upper_bound = 10.0 if has_gov_id else 8.95
            final_score = min(upper_bound, max(0.0, round(computed, 2)))

        band, classification, band_label = self.categorize_score(final_score)
        return MSSResult(
            score=final_score,
            band=band,
            band_label=band_label,
            classification=classification,
            is_mandatory_discard=mandatory_discard,
            components={
                "category_base": round(base_cat_score, 2),
                "max_entity_weighted": round(max_entity_score, 2),
                "harm_and_identifiability": round(identifiability_signal, 2),
                "medical_or_financial_confidentiality": round(max(financial_signal, medical_signal), 2),
                "future_assistance_utility_offset": round(utility_adjustment, 2),
                "co_occurrence_bonus": round(co_occurrence_bonus, 2),
                "domain_risk_adjustment": round(domain_adjustment, 2),
            },
            entity_contributions=contributions,
        )

    def calculate_for_entity(self, detection: dict[str, Any]) -> MSSResult:
        """Compute individual MSS for a single detected sensitive entity."""
        ent_type = str(detection.get("type", "UNKNOWN"))
        ent_cat = str(
            detection.get("sensitivity_category") or ENTITY_TO_CATEGORY.get(ent_type, "personal_identifier")
        )
        return self.calculate(ent_cat, [detection], required_for_assistance=True)
