"""Privacy-safe audit logger and application log filter scrubbing raw PHI and secrets."""

from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from backend.database.models import AuditLog

_SENSITIVE_VALUE_PATTERNS = [
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bpk_(?:live|test)_[A-Za-z0-9]{12,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?i)\b(?:password|passcode|api[_-]?key|secret[_-]?key|token|cvv)\s*(?:is|=|:)\s*[^\s,;'\"]+"),
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    re.compile(r"\b(?:\d{4}[\s-]?){3}\d{3,4}\b"),
    re.compile(r"(?<!\d)[6-9]\d{9}(?!\d)"),
    re.compile(r"\b(?:MRN|UHID|PID|MG-[A-Z0-9]{2,8}|CLM)-[A-Z0-9-]{3,20}\b"),
]


def scrub_sensitive_text(text: str, max_len: int = 500) -> str:
    """Defense-in-depth scrub ensuring no raw sensitive identifiers ever enter logs."""
    cleaned = text
    for pattern in _SENSITIVE_VALUE_PATTERNS:
        cleaned = pattern.sub("[REDACTED_ENTITY]", cleaned)
    return cleaned[:max_len]


class SensitiveDataLogFilter(logging.Filter):
    """Logging filter that redacts credentials, emails, IDs, and PHI from application log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            scrubbed = scrub_sensitive_text(rendered, max_len=2000)
            record.msg = scrubbed
            record.args = ()
        except Exception:
            pass
        return True


def install_sensitive_log_filter() -> None:
    """Attach SensitiveDataLogFilter to memoryguard and uvicorn loggers."""
    flt = SensitiveDataLogFilter()
    for name in ("memoryguard", "uvicorn", "uvicorn.error", "uvicorn.access", ""):
        target = logging.getLogger(name)
        if not any(isinstance(f, SensitiveDataLogFilter) for f in target.filters):
            target.addFilter(flt)


def _sanitize_metadata(metadata: dict[str, Any] | None) -> dict[str, Any] | None:
    if metadata is None:
        return None
    sanitized: dict[str, Any] = {}
    blocked_keys = {"raw", "plaintext", "password", "secret", "token", "entity", "value", "content"}
    for key, val in metadata.items():
        if key.lower() in blocked_keys:
            continue
        if isinstance(val, str):
            sanitized[key] = scrub_sensitive_text(val)
        elif isinstance(val, (int, float, bool)) or val is None:
            sanitized[key] = val
        elif isinstance(val, list):
            sanitized[key] = [scrub_sensitive_text(str(item)) for item in val[:25]]
        elif isinstance(val, dict):
            sanitized[key] = _sanitize_metadata(val)
    return sanitized


class AuditLogger:
    """Persists sanitized MemoryGuard privacy and retrieval audit events."""

    @staticmethod
    def log_event(
        db: Session,
        *,
        user_id: str,
        event_type: str,
        decision_reason: str,
        memory_id: str | None = None,
        detected_entity_category: str | None = None,
        mss_score: float | None = None,
        policy_action: str | None = None,
        encryption_status: bool = False,
        discard_status: bool = False,
        retrieval_decision: str | None = None,
        processing_duration_ms: float | None = None,
        metadata: dict[str, Any] | None = None,
        commit: bool = False,
    ) -> AuditLog:
        entry = AuditLog(
            user_id=user_id,
            memory_id=memory_id,
            event_type=event_type,
            detected_entity_category=scrub_sensitive_text(detected_entity_category)[:128]
            if detected_entity_category
            else None,
            mss_score=mss_score,
            policy_action=policy_action,
            decision_reason=scrub_sensitive_text(decision_reason),
            encryption_status=encryption_status,
            discard_status=discard_status,
            retrieval_decision=retrieval_decision,
            processing_duration_ms=round(processing_duration_ms, 2)
            if processing_duration_ms is not None
            else None,
            metadata_json=_sanitize_metadata(metadata),
        )
        db.add(entry)
        if commit:
            db.commit()
            db.refresh(entry)
        else:
            db.flush()
        return entry
