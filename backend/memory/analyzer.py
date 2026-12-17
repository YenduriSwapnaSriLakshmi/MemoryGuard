"""Memory Analyzer: extracts candidate long-term memories from user conversations and documents."""

from __future__ import annotations

import re
from dataclasses import dataclass

from backend.detection.detector import HybridDetector

_QUESTION_PREFIXES = (
    "what ",
    "which ",
    "who ",
    "where ",
    "when ",
    "why ",
    "how ",
    "can you",
    "could you",
    "would you",
    "do you",
    "does my",
    "is my",
    "are ",
    "tell me",
    "show me",
    "explain ",
    "summarize ",
    "list ",
    "please summarize",
    "help me",
)

_GREETING_ONLY = {
    "hi",
    "hii",
    "hello",
    "helo",
    "hey",
    "thanks",
    "thank you",
    "ok",
    "okay",
    "bye",
    "goodbye",
    "good morning",
    "good afternoon",
    "good evening",
}

_PREFERENCE_PATTERNS = [
    re.compile(r"(?i)\bmy\s+favorite\s+[a-z\s]{2,30}\s+is\s+"),
    re.compile(r"(?i)\bi\s+(?:really\s+)?(?:like|love|enjoy)\s+"),
    re.compile(r"(?i)\bi\s+prefer\s+"),
    re.compile(r"(?i)\bplease\s+(?:always\s+)?(?:give|use|provide)\s+(?:detailed|concise|brief|short|bullet)"),
]

_COMMUNICATION_PATTERNS = [
    re.compile(r"(?i)\bi\s+prefer\s+(?:detailed|concise|brief|simple|step-by-step|bullet)\b"),
    re.compile(r"(?i)\bexplain\s+(?:things\s+)?(?:in\s+detail|briefly|simply)\b"),
    re.compile(r"(?i)\bcommunication\s+(?:style|preference)\b"),
]

_EDUCATION_OCCUPATION_PATTERNS = [
    re.compile(r"(?i)\bi\s+am\s+(?:studying|majoring\s+in|a\s+student\s+of|at)\s+"),
    re.compile(r"(?i)\bi\s+study\s+(?:at|in)?\s*"),
    re.compile(r"(?i)\bi\s+work\s+(?:as|at|in)\s+"),
    re.compile(r"(?i)\bmy\s+(?:major|degree|profession|occupation|job|college|university|school|branch|course|company)\s+is\s+"),
]

_LOCATION_PATTERNS = [
    re.compile(r"(?i)\bi\s+(?:live|stay|reside)\s+in\s+"),
    re.compile(r"(?i)\bi\s+am\s+(?:from|based\s+in|located\s+in)\s+"),
]

_NAME_PATTERNS = [
    re.compile(r"(?i)\b(?:my\s+name\s+is|i\s+am\s+called|patient\s*(?:full\s*)?name\s*(?:is|:))\s+[A-Za-z]"),
]


@dataclass
class MemoryCandidate:
    """Structured memory candidate extracted prior to MemoryGuard policy validation."""

    content: str
    category: str
    extraction_reason: str


class MemoryAnalyzer:
    """Identifies long-term memory candidates while filtering transient questions and noise."""

    def __init__(self, detector: HybridDetector | None = None) -> None:
        self.detector = detector or HybridDetector()

    @staticmethod
    def _split_sentences(text: str) -> list[str]:
        parts = re.split(
            r"(?<=[.!?])\s+|\n+|;\s+|\s*,?\s+\band\s+(?=(?:my\s+|i\s+|i'm\s+|password\b|passcode\b|api[_-]?key\b|email\b|phone\b|mobile\b|address\b|dob\b|mrn\b|patient\b|policy\b|diagnosis\b))",
            text.strip(),
            flags=re.IGNORECASE,
        )
        return [p.strip(" ,;") for p in parts if p and p.strip(" ,;")]

    @staticmethod
    def _is_transient_question(sentence: str) -> bool:
        lower = sentence.lower().strip()
        if lower.rstrip("?.!") in _GREETING_ONLY:
            return True
        if lower.endswith("?"):
            return True
        return any(lower.startswith(prefix) for prefix in _QUESTION_PREFIXES)

    def _classify_statement(self, sentence: str, detections: list[dict]) -> tuple[str, str] | None:
        det_categories = {str(d.get("sensitivity_category", "")) for d in detections}
        det_types = {str(d.get("type", "")) for d in detections}

        # Enforce mandatory or domain categories in strict sensitivity order
        if "credential_secret" in det_categories or det_types & {"PASSWORD", "API_KEY", "AUTH_TOKEN", "CVV"}:
            return "credential_secret", "Credential or secret disclosure intercepted for mandatory discard"
        if "government_identifier" in det_categories:
            return "government_identifier", "Government identifier detected in statement"
        if "financial" in det_categories:
            return "financial", "Financial identifier detected in statement"
        if "medical_clinical" in det_categories:
            return "medical_clinical", "Healthcare or clinical detail detected in statement"
        if "insurance_information" in det_categories:
            return "insurance_information", "Insurance policy or claim identifier detected in statement"
        if "address" in det_categories or "ADDRESS" in det_types:
            return "address", "Residential address detected in statement"
        if "contact_information" in det_categories:
            return "contact_information", "Contact information disclosure detected"

        if any(p.search(sentence) for p in _NAME_PATTERNS):
            return "general_preference", "User or patient name permitted for memory storage"
        if "DATE_OF_BIRTH" in det_types or "GENDER" in det_types:
            return "personal_identifier", "Personal identity attribute requiring masking or encryption"

        if any(p.search(sentence) for p in _COMMUNICATION_PATTERNS):
            return "communication_preference", "Communication preference statement"
        if any(p.search(sentence) for p in _EDUCATION_OCCUPATION_PATTERNS):
            return "education_occupation", "Education or occupation background statement"
        if any(p.search(sentence) for p in _LOCATION_PATTERNS):
            return "location_general", "General location preference or residence city"
        if any(p.search(sentence) for p in _PREFERENCE_PATTERNS):
            return "general_preference", "User preference statement"

        if "personal_identifier" in det_categories and not self._is_transient_question(sentence):
            return "personal_identifier", "Personal identifier statement"

        return None

    def analyze(self, text: str) -> list[MemoryCandidate]:
        """Extract candidate memories from user text; never stores transient questions."""
        if not text or len(text.strip()) < 4:
            return []

        candidates: list[MemoryCandidate] = []
        seen: set[str] = set()

        for sentence in self._split_sentences(text):
            detections = self.detector.detect(sentence, include_metadata=True)
            is_question = self._is_transient_question(sentence)

            has_sensitive_disclosure = any(
                d.get("sensitivity_category")
                in {
                    "credential_secret",
                    "contact_information",
                    "address",
                    "financial",
                    "government_identifier",
                    "medical_clinical",
                    "insurance_information",
                }
                for d in detections
            )
            if is_question and not has_sensitive_disclosure:
                continue

            classified = self._classify_statement(sentence, detections)
            if classified is None:
                continue

            category, reason = classified
            normalized_key = sentence.lower()
            if normalized_key in seen:
                continue
            seen.add(normalized_key)
            candidates.append(
                MemoryCandidate(
                    content=sentence,
                    category=category,
                    extraction_reason=reason,
                )
            )

        return candidates

    def extract_document_candidates(self, extracted_text: str, max_candidates: int = 20) -> list[MemoryCandidate]:
        """Extract bounded structured memory candidates from PDF/OCR text without copying raw dumps."""
        if not extracted_text or len(extracted_text.strip()) < 4:
            return []

        candidates: list[MemoryCandidate] = []
        seen: set[str] = set()

        for line in self._split_sentences(extracted_text):
            if len(line) < 5 or len(line) > 350:
                continue
            # Skip generic document banners/disclaimers
            lower = line.lower()
            if lower.startswith(("synthetic ", "disclaimer:", "page ", "generated on")):
                continue

            detections = self.detector.detect(line, include_metadata=True)
            if not detections and not any(
                p.search(line)
                for p in (_PREFERENCE_PATTERNS + _COMMUNICATION_PATTERNS + _EDUCATION_OCCUPATION_PATTERNS)
            ):
                continue

            classified = self._classify_statement(line, detections)
            if classified is None:
                continue

            category, reason = classified
            # Ignore generic isolated location/org/date headings unless paired with explicit clinical/identity meaning
            if not detections and category not in {"general_preference", "communication_preference"}:
                continue

            norm = line.lower()
            if norm in seen:
                continue
            seen.add(norm)
            candidates.append(
                MemoryCandidate(
                    content=line,
                    category=category,
                    extraction_reason=f"Extracted document candidate: {reason}",
                )
            )
            if len(candidates) >= max_candidates:
                break

        return candidates
