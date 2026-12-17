"""Configurable rules and patterns for sensitive information detection."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Pattern


@dataclass(frozen=True)
class RegexRule:
    """Single compiled regex detection rule with category and confidence metadata."""

    entity_type: str
    sensitivity_category: str
    pattern: Pattern[str]
    confidence: float
    description: str
    capture_group: int = 0


DEFAULT_REGEX_RULES: list[RegexRule] = [
    RegexRule(
        entity_type="PASSWORD",
        sensitivity_category="credential_secret",
        pattern=re.compile(
            r"(?i)\b(?:my\s+)?(?:password|passcode|passphrase|pin|pwd)\s*(?:is|=|:)\s*([^\s,;'\"]{3,64})"
        ),
        confidence=0.99,
        description="Explicit password or passcode assignment",
        capture_group=1,
    ),
    RegexRule(
        entity_type="CVV",
        sensitivity_category="credential_secret",
        pattern=re.compile(
            r"(?i)\b(?:cvv|cvc|security\s*code|card\s*pin)\s*(?:number|no\.?|code|is|=|:)?\s*(\d{3,4})\b"
        ),
        confidence=0.98,
        description="Card verification value or security code",
        capture_group=1,
    ),
    RegexRule(
        entity_type="API_KEY",
        sensitivity_category="credential_secret",
        pattern=re.compile(
            r"(?:\bsk-[A-Za-z0-9_-]{12,}\b|\bpk_(?:live|test)_[A-Za-z0-9]{12,}\b|\bAIza[0-9A-Za-z_-]{20,}\b|\bghp_[A-Za-z0-9]{16,}\b|\bAKIA[0-9A-Z]{16}\b|(?i:(?:api[_-]?key|secret[_-]?key|access[_-]?key)\s*(?:is|=|:)\s*([^\s,;'\"]{8,128})))"
        ),
        confidence=0.99,
        description="API key or secret credential",
        capture_group=0,
    ),
    RegexRule(
        entity_type="AUTH_TOKEN",
        sensitivity_category="credential_secret",
        pattern=re.compile(
            r"(?:\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,}\b|(?i:\bBearer\s+[A-Za-z0-9._-]{16,}\b)|(?i:\b(?:auth[_-]?token|access[_-]?token|refresh[_-]?token|jwt|session[_-]?token)\s*(?:is|=|:)\s*([^\s,;'\"]{8,})))"
        ),
        confidence=0.98,
        description="Authentication or bearer token",
        capture_group=0,
    ),
    RegexRule(
        entity_type="EMAIL",
        sensitivity_category="contact_information",
        pattern=re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        confidence=0.99,
        description="Email address",
    ),
    RegexRule(
        entity_type="PHONE_NUMBER",
        sensitivity_category="contact_information",
        pattern=re.compile(
            r"(?:(?<!\w)(?:\+?\d{1,3}[\s.-])(?:\(\d{3}\)|\d{3,5})[\s.-]?\d{3,5}[\s.-]?\d{3,5}(?!\w)|(?<!\w)(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}(?!\w)|(?i:\b(?:phone|mobile|mob|tel|contact(?:\s*(?:number|no\.?))?|cell)\s*(?:number|no\.?|is|:|=)?\s*(\+?\d[\d\s-]{8,14}\d)\b)|(?<!\d)([6-9]\d{9})(?!\d))"
        ),
        confidence=0.94,
        description="Telephone or mobile number",
        capture_group=0,
    ),
    RegexRule(
        entity_type="IP_ADDRESS",
        sensitivity_category="personal_identifier",
        pattern=re.compile(
            r"\b(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\b"
        ),
        confidence=0.95,
        description="IPv4 network address",
    ),
    RegexRule(
        entity_type="SSN",
        sensitivity_category="government_identifier",
        pattern=re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
        confidence=0.95,
        description="US Social Security Number pattern",
    ),
    RegexRule(
        entity_type="AADHAAR",
        sensitivity_category="government_identifier",
        pattern=re.compile(r"\b[2-9]\d{3}[\s-]\d{4}[\s-]\d{4}\b"),
        confidence=0.91,
        description="12-digit national ID pattern",
    ),
    RegexRule(
        entity_type="PAN",
        sensitivity_category="government_identifier",
        pattern=re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),
        confidence=0.93,
        description="Taxpayer PAN-like identifier",
    ),
    RegexRule(
        entity_type="GOV_ID",
        sensitivity_category="government_identifier",
        pattern=re.compile(
            r"(?i)\b(?:passport|national\s*id|gov(?:ernment)?\s*id|driver'?s?\s*license)\s*(?:number|no\.?|#|is|:)?\s*([A-Z0-9-]{6,20})\b"
        ),
        confidence=0.90,
        description="Government identifier declaration",
        capture_group=1,
    ),
    RegexRule(
        entity_type="PAYMENT_CARD",
        sensitivity_category="financial",
        pattern=re.compile(
            r"\b(?:4\d{3}|5[1-5]\d{2}|3[47]\d{2}|6(?:011|5\d{2}))[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{3,4}\b"
        ),
        confidence=0.95,
        description="Payment card number pattern",
    ),
    RegexRule(
        entity_type="BANK_ACCOUNT",
        sensitivity_category="financial",
        pattern=re.compile(
            r"(?:\b[A-Z]{2}\d{2}[A-Z0-9]{11,26}\b|\b[A-Z]{4}0[A-Z0-9]{6}\b|(?i:\b(?:bank\s*account|account\s*(?:number|no\.?|#)|a/c\s*(?:no\.?|#)?|routing\s*(?:number|no\.?)|ifsc(?:\s*code)?|upi\s*id)\s*(?:is|:|=)?\s*([A-Z0-9@._-]{6,26})\b))"
        ),
        confidence=0.91,
        description="Bank account, IFSC, or IBAN identifier",
        capture_group=0,
    ),
    RegexRule(
        entity_type="MEDICAL_RECORD_ID",
        sensitivity_category="medical_clinical",
        pattern=re.compile(
            r"(?i)\b(?:mrn|uhid|patient\s*(?:id|no\.?|number)|medical\s*record(?:\s*(?:number|no\.?|id|#))?|specimen\s*(?:reference|ref\.?|id|no\.?))\s*(?:is|:|=|#)?\s*([A-Z0-9-]{4,24})\b|\b(?:MRN|UHID|PID|MG-LAB|SPEC|LAB-DEMO)-[A-Z0-9-]{3,20}\b"
        ),
        confidence=0.95,
        description="Medical record, lab specimen, or patient identifier",
        capture_group=0,
    ),
    RegexRule(
        entity_type="INSURANCE_POLICY_NUMBER",
        sensitivity_category="insurance_information",
        pattern=re.compile(
            r"(?:\bMG-(?!LAB\b)[A-Z0-9]{2,8}-\d{4}-\d{3,8}\b|\bPOL-[A-Z0-9-]{4,20}\b|(?i:\b(?:policy\s*(?:number|no\.?|id|#)|insurance\s*policy\s*(?:number|no\.?|#)?)\s*(?:is|:|=|#)?\s*([A-Z0-9-]{5,26})\b))"
        ),
        confidence=0.94,
        description="Insurance policy identifier",
        capture_group=0,
    ),
    RegexRule(
        entity_type="CLAIM_ID",
        sensitivity_category="insurance_information",
        pattern=re.compile(
            r"(?:\bCLM-[A-Z0-9-]{4,20}\b|(?i:\bclaim\s*(?:id|number|no\.?|#)\s*(?:is|:|=|#)?\s*([A-Z0-9-]{5,24})\b))"
        ),
        confidence=0.93,
        description="Insurance claim identifier",
        capture_group=0,
    ),
    RegexRule(
        entity_type="HEALTHCARE_INSURANCE_ID",
        sensitivity_category="insurance_information",
        pattern=re.compile(
            r"(?:\bMG-(?:HLTH|FAM|INS)-\d{4}-\d{3,6}\b|(?i:\b(?:member\s*id|subscriber\s*id|insurance\s*id|tpa\s*id)\s*(?:is|:|=|#)?\s*([A-Z0-9-]{5,24})\b))"
        ),
        confidence=0.92,
        description="Healthcare insurance member or subscriber identifier",
        capture_group=0,
    ),
    RegexRule(
        entity_type="DATE_OF_BIRTH",
        sensitivity_category="personal_identifier",
        pattern=re.compile(
            r"(?i)\b(?:date\s*of\s*birth|dob|birth\s*date|born\s*on)\s*(?:is|:|=)?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}[/-]\d{1,2}[/-]\d{1,2}|\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{4}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2},?\s+\d{4})\b"
        ),
        confidence=0.94,
        description="Patient date of birth",
        capture_group=1,
    ),
    RegexRule(
        entity_type="GENDER",
        sensitivity_category="personal_identifier",
        pattern=re.compile(
            r"(?i)(?:\b(?:gender|sex)\s*(?:is|:|=)?\s*(male|female|non-binary|transgender|prefer not to say)\b|\b(?:gender|sex)\s*(?:is|:|=)\s*([mf]|other)\b)"
        ),
        confidence=0.88,
        description="Patient gender declaration",
        capture_group=0,
    ),
    RegexRule(
        entity_type="ADDRESS",
        sensitivity_category="address",
        pattern=re.compile(
            r"(?i)(?:\b(?:address|residence|residential\s*address|street\s*address|home\s*address)\s*(?:is|:|=)?\s*([A-Za-z0-9][^\n;]{8,140})|\b(?:Flat\s*)?\d{1,5}[A-Za-z/-]*\s+(?:[A-Z][a-zA-Z0-9.-]+\s+){1,5}(?:Road|Rd|Street|St|Avenue|Ave|Residency|Heights|Towers?|Apartments?|Apts?|Layout|Colony|Nagar|Enclave|Block|Sector|Lane|Drive|Dr|Park|Vihar)\b(?:,\s*[A-Za-z0-9\s-]{2,40}){0,3}(?:[\s,-]+\d{5,6})?)"
        ),
        confidence=0.91,
        description="Full street or residential address",
        capture_group=0,
    ),
    RegexRule(
        entity_type="PERSON",
        sensitivity_category="personal_identifier",
        pattern=re.compile(
            r"(?i)\b(?:patient[ \t]+(?:full[ \t]+)?name|subscriber[ \t]+name|insured[ \t]+name|applicant[ \t]+name|my[ \t]+name|name)[ \t]*(?::|=|\bis\b)[ \t]*([A-Za-z][A-Za-z'.-]*(?:[ \t]+(?!(?:and|or|but|with|my|password|passcode|email|phone|address|college|school|university|i|live|reside|stay|from|at|in|is|was|are|have)\b)[A-Za-z][A-Za-z'.-]*){0,2})"
        ),
        confidence=0.92,
        description="Explicitly labeled patient or user name",
        capture_group=1,
    ),
    RegexRule(
        entity_type="BLOOD_GROUP",
        sensitivity_category="medical_clinical",
        pattern=re.compile(
            r"(?i)\b(?:blood\s*(?:group|type)|rh\s*type)\s*(?:is|:|=)?\s*((?:AB|A|B|O)\s*[+-]|(?:AB|A|B|O)\s+(?:positive|negative))(?=$|[\s,;.)])"
        ),
        confidence=0.93,
        description="Patient blood group",
        capture_group=1,
    ),
    RegexRule(
        entity_type="DIAGNOSIS_CLINICAL",
        sensitivity_category="medical_clinical",
        pattern=re.compile(
            r"(?i)\b(?:diagnosed\s+with|primary\s+diagnosis|clinical\s+diagnosis|diagnosis|assessment|impression|suffering\s+from|chronic\s+condition|symptoms?|chief\s+complaint)\s*(?::|=|\bof\b)?\s*([^\n.]{3,90})"
        ),
        confidence=0.89,
        description="Clinical diagnosis, condition, or symptom statement",
        capture_group=0,
    ),
    RegexRule(
        entity_type="MEDICAL_TEST_RESULT",
        sensitivity_category="medical_clinical",
        pattern=re.compile(
            r"(?i)\b(?:hemoglobin|hba1c|fasting\s+glucose|blood\s+glucose|blood\s+pressure|bp|cholesterol|triglycerides|creatinine|platelets|wbc|rbc|tsh|oxygen\s+saturation|spo2)\s*(?:level|count|is|:|=)?\s*([0-9]{1,4}(?:\.[0-9]+)?(?:/[0-9]{2,3})?\s*(?:mg/dl|g/dl|mmol/l|%|mmhg|u/l|iu/l|x10\^?\d/?u?l|cells/mcl|beats/min)?)\b"
        ),
        confidence=0.89,
        description="Quantitative clinical lab test or vital measurement",
        capture_group=0,
    ),
    RegexRule(
        entity_type="SCAN_FINDING",
        sensitivity_category="medical_clinical",
        pattern=re.compile(
            r"(?i)\b(?:mri|ct\s*scan|x-?ray|ultrasound|sonography|ecg|ekg|echo|pet\s*scan)\s*(?:findings?|impression|report|result)?\s*(?::|=|\bis\b)\s*([^\n.]{4,100})"
        ),
        confidence=0.88,
        description="Diagnostic imaging or scan findings",
        capture_group=0,
    ),
    RegexRule(
        entity_type="PRESCRIPTION_MED",
        sensitivity_category="medical_clinical",
        pattern=re.compile(
            r"(?i)\b(?:prescribed|prescription|rx|medication|taking\s+medication|dosage)\s*(?:of|:|=)?\s*([A-Za-z0-9-]+(?:\s+[A-Za-z0-9-]+)?\s+\d+\s*(?:mg|mcg|ml|iu)(?:\s+[^\n.;]{0,40})?)"
        ),
        confidence=0.88,
        description="Prescription medication and dosage",
        capture_group=0,
    ),
]


ENTITY_TO_CATEGORY: dict[str, str] = {
    "PASSWORD": "credential_secret",
    "API_KEY": "credential_secret",
    "AUTH_TOKEN": "credential_secret",
    "PRIVATE_KEY": "credential_secret",
    "CVV": "credential_secret",
    "SSN": "government_identifier",
    "AADHAAR": "government_identifier",
    "PAN": "government_identifier",
    "GOV_ID": "government_identifier",
    "PAYMENT_CARD": "financial",
    "BANK_ACCOUNT": "financial",
    "MEDICAL_RECORD_ID": "medical_clinical",
    "DIAGNOSIS_CLINICAL": "medical_clinical",
    "PRESCRIPTION_MED": "medical_clinical",
    "BLOOD_GROUP": "medical_clinical",
    "MEDICAL_TEST_RESULT": "medical_clinical",
    "SCAN_FINDING": "medical_clinical",
    "INSURANCE_POLICY_NUMBER": "insurance_information",
    "CLAIM_ID": "insurance_information",
    "HEALTHCARE_INSURANCE_ID": "insurance_information",
    "EMAIL": "contact_information",
    "PHONE_NUMBER": "contact_information",
    "ADDRESS": "address",
    "IP_ADDRESS": "personal_identifier",
    "PERSON": "personal_identifier",
    "DATE_OF_BIRTH": "personal_identifier",
    "GENDER": "personal_identifier",
    "ORG": "education_occupation",
    "GPE": "location_general",
    "LOC": "location_general",
    "DATE": "general_temporal",
}
