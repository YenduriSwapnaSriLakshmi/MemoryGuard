"""Regex-based sensitive entity detector with validation and false-positive guards."""

from __future__ import annotations

import logging
import re
from typing import Iterable

from backend.detection.rules import DEFAULT_REGEX_RULES, RegexRule

logger = logging.getLogger("memoryguard.detection.regex")

_GENERIC_NON_ID_WORDS = {
    "number",
    "none",
    "na",
    "n/a",
    "pending",
    "unknown",
    "report",
    "summary",
    "normal",
    "negative",
    "positive",
    "stable",
}


def _passes_luhn(digits: str) -> bool:
    clean = [int(ch) for ch in digits if ch.isdigit()]
    if len(clean) < 13 or len(clean) > 19:
        return False
    checksum = 0
    parity = len(clean) % 2
    for idx, digit in enumerate(clean):
        if idx % 2 == parity:
            digit *= 2
            if digit > 9:
                digit -= 9
        checksum += digit
    return checksum % 10 == 0


def _extract_match_span(match: re.Match[str], rule: RegexRule) -> tuple[str, int, int]:
    """Select the specific captured identifier group when defined, else matched group."""
    group_idx = rule.capture_group
    if group_idx > 0 and match.lastindex and group_idx <= match.lastindex:
        grp_val = match.group(group_idx)
        if grp_val is not None:
            s, e = match.span(group_idx)
            return grp_val, s, e

    # For alternation regexes with explicit value capture groups, pick the first populated group
    if match.groups():
        for idx in range(1, len(match.groups()) + 1):
            grp_val = match.group(idx)
            if grp_val is not None and grp_val.strip():
                s, e = match.span(idx)
                return grp_val, s, e

    return match.group(0), match.start(0), match.end(0)


class RegexDetector:
    """Detects structured sensitive entities via configurable regular expressions."""

    def __init__(self, rules: Iterable[RegexRule] | None = None) -> None:
        self.rules = list(rules) if rules is not None else list(DEFAULT_REGEX_RULES)

    @staticmethod
    def _validate_candidate(entity_type: str, value: str, full_text: str, start: int, end: int) -> float | None:
        """Apply contextual and structural validation to prevent false positives."""
        stripped = value.strip()
        if not stripped or stripped.lower() in _GENERIC_NON_ID_WORDS:
            return None

        if entity_type == "PAYMENT_CARD":
            digits = [c for c in stripped if c.isdigit()]
            if len(digits) < 13 or len(digits) > 19:
                return None
            return 0.96 if _passes_luhn(stripped) else 0.68

        if entity_type == "PHONE_NUMBER":
            digits = [c for c in stripped if c.isdigit()]
            if len(digits) < 10 or len(digits) > 15:
                return None
            # Reject numbers immediately followed by lab units (e.g. mg/dL, mmHg, g/dL)
            trailing = full_text[end : end + 15].lower()
            if re.match(r"^\s*(?:mg/dl|g/dl|mmol/l|mmhg|iu/l|inr|usd|rs)\b", trailing):
                return None

        if entity_type in {"MEDICAL_RECORD_ID", "INSURANCE_POLICY_NUMBER", "CLAIM_ID", "HEALTHCARE_INSURANCE_ID"}:
            # Must contain at least one digit or length >= 6 to avoid matching English words
            if not any(ch.isdigit() for ch in stripped) or len(stripped) < 5:
                return None

        if entity_type == "BANK_ACCOUNT":
            if not any(ch.isdigit() for ch in stripped):
                return None

        if entity_type == "PERSON":
            tokens = [t for t in re.split(r"\s+", stripped) if t]
            if not tokens:
                return None
            bad_tokens = {"hospital", "clinic", "report", "address", "email", "policy", "diagnosis", "unknown"}
            if all(tok.lower() in bad_tokens for tok in tokens):
                return None

        if entity_type == "ADDRESS":
            # Require either an explicit address prefix or digits + street/city cues
            if not any(ch.isdigit() for ch in stripped) and "," not in stripped:
                return None

        return 1.0

    def detect(self, text: str) -> list[dict]:
        """Scan text and return standardized sensitive entity matches."""
        if not text:
            return []

        results: list[dict] = []
        for rule in self.rules:
            try:
                for match in rule.pattern.finditer(text):
                    value, start, end = _extract_match_span(match, rule)
                    cleaned = value.strip()
                    if not cleaned:
                        continue
                    # Trim edge whitespace from spans cleanly
                    left_trim = len(value) - len(value.lstrip())
                    right_trim = len(value) - len(value.rstrip())
                    start += left_trim
                    end -= right_trim

                    validation = self._validate_candidate(rule.entity_type, cleaned, text, start, end)
                    if validation is None:
                        continue

                    confidence = rule.confidence if validation >= 1.0 else validation
                    results.append(
                        {
                            "entity": cleaned,
                            "type": rule.entity_type,
                            "start": start,
                            "end": end,
                            "confidence": round(confidence, 2),
                            "source": "regex",
                            "sensitivity_category": rule.sensitivity_category,
                        }
                    )
            except Exception as exc:
                logger.warning("Regex rule %s failed safely: %s", rule.entity_type, exc)
        return results
