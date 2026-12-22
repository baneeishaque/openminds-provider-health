"""Recursive secret redaction for logs, events, and artifacts."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

REDACTED = "<redacted>"

SECRET_KEY_RE = re.compile(
    r"(api[_-]?key|auth(orization)?|bearer|cookie|credential|password|private[_-]?key|"
    r"refresh[_-]?token|secret|session[_-]?token|token)",
    re.IGNORECASE,
)
SECRET_VALUE_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"\bgsk_[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9._-]{20,}\b"),
    re.compile(r"\bbot[0-9]{5,}:[A-Za-z0-9_-]{10,}\b"),
    re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/-]{8,}=*"),
)


def redact_string(value: str) -> str:
    """Redact known secret shapes inside one string."""
    result = value
    for pattern in SECRET_VALUE_PATTERNS:
        if pattern.groups:
            result = pattern.sub(rf"\1{REDACTED}", result)
        else:
            result = pattern.sub(REDACTED, result)
    return result


def redact(value: Any) -> Any:
    """Recursively redact mappings, sequences, and secret-shaped strings."""
    if isinstance(value, Mapping):
        return {
            str(key): REDACTED if SECRET_KEY_RE.search(str(key)) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, str):
        return redact_string(value)
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        return [redact(item) for item in value]
    if isinstance(value, bytes):
        return REDACTED
    return value


def redact_headers(headers: Mapping[str, str]) -> dict[str, str]:
    """Return headers with sensitive values removed."""
    return {
        key: REDACTED if SECRET_KEY_RE.search(key) else redact_string(value)
        for key, value in headers.items()
    }
