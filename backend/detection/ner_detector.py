"""NLP NER detector using spaCy and Microsoft Presidio with custom healthcare/insurance recognizers."""

from __future__ import annotations

import logging
import re
from typing import Any

from backend.config import get_settings
from backend.detection.rules import ENTITY_TO_CATEGORY

logger = logging.getLogger("memoryguard.detection.ner")

SPACY_ENTITY_LABELS = {
    "PERSON": ("PERSON", 0.85),
    "GPE": ("GPE", 0.82),
    "LOC": ("LOC", 0.80),
    "ORG": ("ORG", 0.78),
    "DATE": ("DATE", 0.75),
}

PRESIDIO_LABEL_MAP = {
    "EMAIL_ADDRESS": "EMAIL",
    "PHONE_NUMBER": "PHONE_NUMBER",
    "CREDIT_CARD": "PAYMENT_CARD",
    "US_SSN": "SSN",
    "IP_ADDRESS": "IP_ADDRESS",
    "PERSON": "PERSON",
    "LOCATION": "LOC",
    "IBAN_CODE": "BANK_ACCOUNT",
    "MEDICAL_LICENSE": "MEDICAL_RECORD_ID",
    "MG_INSURANCE_POLICY": "INSURANCE_POLICY_NUMBER",
    "MG_MEDICAL_RECORD_ID": "MEDICAL_RECORD_ID",
    "MG_CLAIM_ID": "CLAIM_ID",
}

_NON_PERSON_TERMS = {
    "java",
    "python",
    "memoryguard",
    "hemoglobin",
    "hba1c",
    "glucose",
    "creatinine",
    "hypertension",
    "diabetes",
    "bronchitis",
    "pneumonia",
    "diagnosis",
    "prescription",
    "hospital",
    "insurance",
    "synthetic",
    "patient",
    "report",
    "summary",
    "inpatient",
    "outpatient",
    "normal",
    "negative",
    "positive",
    "mg/dl",
    "g/dl",
    "mmhg",
    "inr",
    "paracetamol",
    "metformin",
    "amoxicillin",
}

_NON_PERSON_PATTERN = re.compile(r"(?i)^(?:[A-Z]{2,5}-\d+|\d+(?:\.\d+)?)$")

_SHARED_SPACY_CACHE: dict[str, Any] = {}
_SHARED_PRESIDIO_CACHE: dict[str, Any] = {}


def _is_valid_ner_person(text_val: str) -> bool:
    cleaned = text_val.strip()
    if len(cleaned) < 3 or len(cleaned) > 60:
        return False
    if _NON_PERSON_PATTERN.match(cleaned) or any(ch.isdigit() for ch in cleaned):
        return False
    tokens = [t.strip(".,:;()").lower() for t in cleaned.split() if t.strip(".,:;()")]
    if not tokens:
        return False
    if all(tok in _NON_PERSON_TERMS for tok in tokens):
        return False
    # Single-word PERSON entities from statistical NER often cause false positives on headings/clinical words
    if len(tokens) == 1 and tokens[0] in _NON_PERSON_TERMS:
        return False
    return True


def _register_custom_presidio_recognizers(engine: Any) -> None:
    """Register domain-specific healthcare and insurance recognizers on Presidio AnalyzerEngine."""
    from presidio_analyzer import Pattern, PatternRecognizer

    insurance_recognizer = PatternRecognizer(
        supported_entity="MG_INSURANCE_POLICY",
        name="MemoryGuardInsurancePolicyRecognizer",
        patterns=[
            Pattern(
                name="mg_policy_number",
                regex=r"\bMG-(?!LAB\b)[A-Z0-9]{2,8}-\d{4}-\d{3,8}\b|\bPOL-[A-Z0-9-]{4,20}\b",
                score=0.92,
            )
        ],
        context=["policy", "insurance", "member", "plan", "coverage"],
    )
    mrn_recognizer = PatternRecognizer(
        supported_entity="MG_MEDICAL_RECORD_ID",
        name="MemoryGuardMedicalRecordRecognizer",
        patterns=[
            Pattern(
                name="mrn_id",
                regex=r"\b(?:MRN|UHID|PID|MG-LAB|SPEC|LAB-DEMO)-[A-Z0-9-]{3,20}\b",
                score=0.94,
            )
        ],
        context=["mrn", "uhid", "patient", "medical", "record", "hospital", "specimen", "lab"],
    )
    claim_recognizer = PatternRecognizer(
        supported_entity="MG_CLAIM_ID",
        name="MemoryGuardClaimIdRecognizer",
        patterns=[
            Pattern(
                name="claim_id",
                regex=r"\bCLM-[A-Z0-9-]{4,20}\b",
                score=0.92,
            )
        ],
        context=["claim", "reimbursement", "insurance"],
    )

    engine.registry.add_recognizer(insurance_recognizer)
    engine.registry.add_recognizer(mrn_recognizer)
    engine.registry.add_recognizer(claim_recognizer)


class NERDetector:
    """Extracts named entities via spaCy and Microsoft Presidio with custom recognizers."""

    def __init__(self, spacy_model: str | None = None, enable_presidio: bool = True) -> None:
        self.spacy_model_name = spacy_model or get_settings().spacy_model
        self.enable_presidio = enable_presidio

    def _ensure_spacy(self) -> Any:
        if self.spacy_model_name in _SHARED_SPACY_CACHE:
            return _SHARED_SPACY_CACHE[self.spacy_model_name]
        try:
            import spacy

            nlp = spacy.load(self.spacy_model_name)
        except Exception as exc:
            logger.warning(
                "spaCy model '%s' unavailable (%s). NER detection will degrade gracefully.",
                self.spacy_model_name,
                exc,
            )
            nlp = None
        _SHARED_SPACY_CACHE[self.spacy_model_name] = nlp
        return nlp

    def _ensure_presidio(self) -> Any:
        if not self.enable_presidio:
            return None
        if self.spacy_model_name in _SHARED_PRESIDIO_CACHE:
            return _SHARED_PRESIDIO_CACHE[self.spacy_model_name]

        try:
            from presidio_analyzer import AnalyzerEngine
            from presidio_analyzer.nlp_engine import NlpEngineProvider

            provider = NlpEngineProvider(
                nlp_configuration={
                    "nlp_engine_name": "spacy",
                    "models": [{"lang_code": "en", "model_name": self.spacy_model_name}],
                }
            )
            nlp_engine = provider.create_engine()
            # Reuse Presidio's loaded spaCy pipeline in _SHARED_SPACY_CACHE to halve RAM usage (~512MB free tier)
            if self.spacy_model_name not in _SHARED_SPACY_CACHE and hasattr(nlp_engine, "nlp"):
                shared_nlp = nlp_engine.nlp.get("en")
                if shared_nlp is not None:
                    _SHARED_SPACY_CACHE[self.spacy_model_name] = shared_nlp
            engine = AnalyzerEngine(nlp_engine=nlp_engine, supported_languages=["en"])
            _register_custom_presidio_recognizers(engine)
        except Exception as exc:
            logger.info("Presidio analyzer unavailable or disabled (%s).", exc)
            engine = None

        _SHARED_PRESIDIO_CACHE[self.spacy_model_name] = engine
        return engine

    def detect(self, text: str) -> list[dict]:
        """Run spaCy NER and Microsoft Presidio safely without raising."""
        if not text:
            return []

        results: list[dict] = []

        # Initialize Presidio first so it populates _SHARED_SPACY_CACHE without duplicate model loading
        presidio = self._ensure_presidio()
        nlp = self._ensure_spacy()
        if nlp is not None:
            try:
                doc = nlp(text)
                for ent in doc.ents:
                    mapped = SPACY_ENTITY_LABELS.get(ent.label_)
                    if mapped is None:
                        continue
                    ent_type, confidence = mapped
                    if ent_type == "PERSON" and not _is_valid_ner_person(ent.text):
                        continue
                    results.append(
                        {
                            "entity": ent.text,
                            "type": ent_type,
                            "start": ent.start_char,
                            "end": ent.end_char,
                            "confidence": confidence,
                            "source": "spacy",
                            "sensitivity_category": ENTITY_TO_CATEGORY.get(
                                ent_type, "personal_identifier"
                            ),
                        }
                    )
            except Exception as exc:
                logger.warning("spaCy NER execution failed safely: %s", exc)

        if presidio is not None:
            try:
                analyzed = presidio.analyze(text=text, language="en")
                for item in analyzed:
                    if float(item.score) < 0.60:
                        continue
                    mapped_type = PRESIDIO_LABEL_MAP.get(item.entity_type)
                    if mapped_type is None:
                        continue
                    ent_text = text[item.start : item.end]
                    if mapped_type == "PERSON" and not _is_valid_ner_person(ent_text):
                        continue
                    if mapped_type == "PHONE_NUMBER" and sum(c.isdigit() for c in ent_text) < 10:
                        continue
                    results.append(
                        {
                            "entity": ent_text,
                            "type": mapped_type,
                            "start": item.start,
                            "end": item.end,
                            "confidence": round(float(item.score), 2),
                            "source": "presidio",
                            "sensitivity_category": ENTITY_TO_CATEGORY.get(
                                mapped_type, "personal_identifier"
                            ),
                        }
                    )
            except Exception as exc:
                logger.warning("Presidio NER execution failed safely: %s", exc)

        return results
