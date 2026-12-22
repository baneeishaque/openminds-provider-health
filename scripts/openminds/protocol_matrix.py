"""Protocol route matrix and classification."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Callable, Sequence

from .canonical import canonical_json


@dataclass(frozen=True)
class ProtocolSpec:
    """One protocol surface to probe."""

    name: str
    method: str
    path: str
    body: dict | None = None


DEFAULT_PROTOCOLS = (
    ProtocolSpec("responses", "POST", "/v1/responses"),
    ProtocolSpec("chat-completions", "POST", "/v1/chat/completions"),
    ProtocolSpec("completions", "POST", "/v1/completions"),
    ProtocolSpec("anthropic-messages", "POST", "/v1/messages"),
    ProtocolSpec("embeddings", "POST", "/v1/embeddings"),
    ProtocolSpec("images", "POST", "/v1/images/generations"),
)

SUPPORTED = "supported"
AUTH_REQUIRED = "auth_required"
UNSUPPORTED_ENDPOINT = "unsupported_endpoint"
MODEL_INCOMPATIBLE = "model_incompatible"
RATE_LIMITED = "rate_limited"
QUOTA_BLOCKED = "quota_blocked"
ERROR = "error"
UNKNOWN = "unknown"


def classify(status: int, body: str) -> str:
    """Classify one probe response without assuming success from a route alone."""
    lowered = body.lower()
    if 200 <= status < 300:
        return SUPPORTED
    if status in (401, 403):
        return AUTH_REQUIRED
    if status == 402:
        return QUOTA_BLOCKED
    if status == 429:
        return RATE_LIMITED
    if status == 404:
        return UNSUPPORTED_ENDPOINT if "unsupported" in lowered or "not found" in lowered else UNKNOWN
    if status == 400:
        return MODEL_INCOMPATIBLE
    if status >= 500:
        return ERROR
    return UNKNOWN


def build_matrix(
    protocols: Sequence[ProtocolSpec],
    probe: Callable[[ProtocolSpec], tuple[int, str]],
) -> dict[str, str]:
    """Probe every protocol once and return a sorted classification map."""
    return {spec.name: classify(*probe(spec)) for spec in protocols}


def matrix_sha256(matrix: dict[str, str]) -> str:
    """Return a stable hash of a protocol matrix."""
    return hashlib.sha256(canonical_json(matrix).encode()).hexdigest()


def matrix_diff(before: dict[str, str], after: dict[str, str]) -> dict[str, dict[str, str | None]]:
    """Return changed cells with before/after values."""
    return {
        key: {"before": before.get(key), "after": after.get(key)}
        for key in sorted(set(before) | set(after))
        if before.get(key) != after.get(key)
    }


def matrix_json(matrix: dict[str, str]) -> str:
    """Render a matrix deterministically."""
    return json.dumps(matrix, sort_keys=True, indent=2)
