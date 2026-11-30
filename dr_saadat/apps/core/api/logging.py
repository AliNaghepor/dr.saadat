"""Structured, credential-redacting application log formatting."""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime

from dr_saadat.apps.core.api.request_context import get_current_request_id

_REDACTION_PATTERNS = (
    (
        re.compile(r"(?i)\b(postgres(?:ql)?://)[^\s/@]+(?::[^\s/@]*)?@"),
        r"\1[REDACTED]@",
    ),
    (
        re.compile(
            r"""(?i)\b(password|passwd|secret(?:_key)?|token|api[_-]?key|authorization|patient[_-]?(?:name|id)|national[_-]?code|phone(?:[_-]?number)?|date[_-]?of[_-]?birth|dob|diagnosis|medical[_-]?(?:record|history|note)|clinical[_-]?(?:note|data)|treatment|allerg(?:y|ies)|medication|address|email)\b(\s*[=:]\s*)(?:"[^"]*"|'[^']*'|.*?)(?=\s+\b(?:password|passwd|secret(?:_key)?|token|api[_-]?key|authorization|patient[_-]?(?:name|id)|national[_-]?code|phone(?:[_-]?number)?|date[_-]?of[_-]?birth|dob|diagnosis|medical[_-]?(?:record|history|note)|clinical[_-]?(?:note|data)|treatment|allerg(?:y|ies)|medication|address|email)\b\s*[=:]|[,;]|$)"""
        ),
        r"\1\2[REDACTED]",
    ),
    (
        re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+"),
        "Bearer [REDACTED]",
    ),
)


def _redact_sensitive_values(message: str) -> str:
    for pattern, replacement in _REDACTION_PATTERNS:
        message = pattern.sub(replacement, message)
    return message


class SafeJSONFormatter(logging.Formatter):
    """Emit a fixed JSON field allowlist and omit exception/stack details."""

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, tz=UTC)
        payload = {
            "timestamp": timestamp.isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": _redact_sensitive_values(record.getMessage()),
            "request_id": get_current_request_id() or "unavailable",
        }
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
