"""Hybrid sensitive information detection engine combining Regex, spaCy NER, and Presidio."""

from __future__ import annotations

from typing import Sequence

from backend.detection.ner_detector import NERDetector
from backend.detection.regex_detector import RegexDetector

# Higher rank wins when resolving overlapping spans
TYPE_PRIORITY: dict[str, int] = {
    "PASSWORD": 100,
    "CVV": 100,
    "API_KEY": 100,
    "AUTH_TOKEN": 100,
    "PRIVATE_KEY": 100,
    "PAYMENT_CARD": 92,
    "BANK_ACCOUNT": 90,
    "SSN": 92,
    "AADHAAR": 92,
    "PAN": 88,
    "GOV_ID": 88,
    "MEDICAL_RECORD_ID": 86,
    "INSURANCE_POLICY_NUMBER": 86,
    "CLAIM_ID": 85,
    "HEALTHCARE_INSURANCE_ID": 84,
    "DATE_OF_BIRTH": 84,
    "EMAIL": 86,
    "PHONE_NUMBER": 84,
    "ADDRESS": 82,
    "DIAGNOSIS_CLINICAL": 80,
    "PRESCRIPTION_MED": 78,
    "SCAN_FINDING": 78,
    "MEDICAL_TEST_RESULT": 76,
    "BLOOD_GROUP": 76,
    "IP_ADDRESS": 74,
    "GENDER": 62,
    "PERSON": 60,
    "ORG": 40,
    "GPE": 35,
    "LOC": 35,
    "DATE": 25,
}

# Standard placeholder tags per entity type for redaction/masking
_MASK_TAGS: dict[str, str] = {
    "PERSON": "[PERSON]",
    "EMAIL": "[EMAIL]",
    "ADDRESS": "[ADDRESS]",
    "DATE_OF_BIRTH": "[DOB_REDACTED]",
    "PASSWORD": "[DISCARDED]",
    "API_KEY": "[DISCARDED]",
    "AUTH_TOKEN": "[DISCARDED]",
    "PRIVATE_KEY": "[DISCARDED]",
    "CVV": "[DISCARDED]",
}


def format_masked_entity(entity_type: str, value: str) -> str:
    """Apply format-preserving masking or typed placeholder redaction."""
    if entity_type in _MASK_TAGS:
        return _MASK_TAGS[entity_type]

    if entity_type == "PHONE_NUMBER":
        digits = [ch for ch in value if ch.isdigit()]
        if len(digits) >= 4:
            masked_digits = "X" * (len(digits) - 4) + "".join(digits[-4:])
            return masked_digits
        return "XXXXXX"

    if entity_type in {"INSURANCE_POLICY_NUMBER", "HEALTHCARE_INSURANCE_ID", "CLAIM_ID"}:
        parts = value.split("-")
        if len(parts) >= 3:
            return f"{parts[0]}-{parts[1]}-****"
        if len(value) > 4:
            return value[:4] + "****"
        return "[INSURANCE_ID]"

    if entity_type == "MEDICAL_RECORD_ID":
        parts = value.split("-")
        if len(parts) >= 2:
            return f"{parts[0]}-****"
        return "[PATIENT_ID]"

    if entity_type == "PAYMENT_CARD":
        digits = [ch for ch in value if ch.isdigit()]
        if len(digits) >= 4:
            return "****-****-****-" + "".join(digits[-4:])
        return "[PAYMENT_CARD]"

    if entity_type == "BANK_ACCOUNT":
        if len(value) > 4:
            return "*" * (len(value) - 4) + value[-4:]
        return "[BANK_ACCOUNT]"

    if len(value) > 4:
        return f"[{entity_type}_REDACTED]"
    return f"[{entity_type}]"


def _spans_overlap(a: dict, b: dict) -> bool:
    return a["start"] < b["end"] and b["start"] < a["end"]


def _choose_preferred(existing: dict, candidate: dict) -> dict:
    if abs(candidate["confidence"] - existing["confidence"]) >= 0.3:
        winner = candidate if candidate["confidence"] > existing["confidence"] else existing
    else:
        existing_prio = TYPE_PRIORITY.get(existing["type"], 10)
        cand_prio = TYPE_PRIORITY.get(candidate["type"], 10)
        if cand_prio != existing_prio:
            winner = candidate if cand_prio > existing_prio else existing
        elif candidate["confidence"] != existing["confidence"]:
            winner = candidate if candidate["confidence"] > existing["confidence"] else existing
        else:
            len_exist = existing["end"] - existing["start"]
            len_cand = candidate["end"] - candidate["start"]
            winner = candidate if len_cand >= len_exist else existing

    if existing["source"] != candidate["source"]:
        merged = dict(winner)
        merged["source"] = "hybrid"
        return merged
    return winner


class HybridDetector:
    """Combines regex and NER detectors, merges duplicates, and provides safe redaction/masking."""

    def __init__(
        self,
        regex_detector: RegexDetector | None = None,
        ner_detector: NERDetector | None = None,
    ) -> None:
        self.regex_detector = regex_detector or RegexDetector()
        self.ner_detector = ner_detector or NERDetector()

    def detect(self, text: str, include_metadata: bool = False) -> list[dict]:
        """Detect sensitive entities and deduplicate overlapping matches."""
        if not text:
            return []

        raw_matches = self.regex_detector.detect(text) + self.ner_detector.detect(text)
        raw_matches.sort(
            key=lambda m: (
                m["start"],
                -TYPE_PRIORITY.get(m["type"], 10),
                -m["confidence"],
                -(m["end"] - m["start"]),
            )
        )

        merged: list[dict] = []
        for candidate in raw_matches:
            if candidate["start"] >= candidate["end"]:
                continue
            replaced = False
            for idx, existing in enumerate(merged):
                if _spans_overlap(existing, candidate):
                    merged[idx] = _choose_preferred(existing, candidate)
                    replaced = True
                    break
            if not replaced:
                merged.append(candidate)

        if include_metadata:
            return merged

        return [
            {
                "entity": item["entity"],
                "type": item["type"],
                "start": item["start"],
                "end": item["end"],
                "confidence": item["confidence"],
            }
            for item in merged
        ]

    @staticmethod
    def redact_text(text: str, detections: Sequence[dict]) -> str:
        """Replace detected sensitive spans with safe non-identifying placeholders."""
        if not text or not detections:
            return text
        ordered = sorted(detections, key=lambda d: d["start"], reverse=True)
        redacted = text
        for det in ordered:
            start = max(0, int(det["start"]))
            end = min(len(redacted), int(det["end"]))
            if start < end:
                tag = format_masked_entity(str(det["type"]), redacted[start:end])
                if not tag.startswith("[") and not tag.startswith("X"):
                    tag = f"[{det['type']}_REDACTED]"
                elif det["type"] in {
                    "MEDICAL_RECORD_ID",
                    "INSURANCE_POLICY_NUMBER",
                    "CLAIM_ID",
                    "HEALTHCARE_INSURANCE_ID",
                    "PHONE_NUMBER",
                }:
                    tag = format_masked_entity(str(det["type"]), redacted[start:end])
                redacted = redacted[:start] + tag + redacted[end:]
        return redacted

    @staticmethod
    def mask_text(text: str, detections: Sequence[dict]) -> str:
        """Mask sensitive spans according to MemoryGuard's typed masking rules."""
        if not text or not detections:
            return text
        ordered = sorted(detections, key=lambda d: d["start"], reverse=True)
        masked = text
        for det in ordered:
            start = max(0, int(det["start"]))
            end = min(len(masked), int(det["end"]))
            if start >= end:
                continue
            val = masked[start:end]
            masked_val = format_masked_entity(str(det["type"]), val)
            masked = masked[:start] + masked_val + masked[end:]
        return masked
