"""Budgeted model availability probes."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Iterable, Sequence


@dataclass(frozen=True)
class ProbeResult:
    """One model probe outcome."""

    model_id: str
    status: int
    ok: bool
    latency_ms: float
    error_code: str | None = None
    usage: dict[str, int] = field(default_factory=dict)


def select_models(
    catalog: Sequence[str],
    *,
    changed: Iterable[str] = (),
    previously_failing: Iterable[str] = (),
    max_calls: int,
) -> list[str]:
    """Select unique models by changed, failing, then round-robin priority."""
    canonical = list(dict.fromkeys(catalog))
    known = set(canonical)
    ordered: list[str] = []
    for group in (
        [model for model in changed if model in known],
        [model for model in previously_failing if model in known],
        canonical,
    ):
        for model in group:
            if model not in ordered:
                ordered.append(model)
    return ordered[: max(0, max_calls)]


def summarize(results: Sequence[ProbeResult]) -> dict[str, object]:
    """Summarize probe outcomes without prompt or completion text."""
    return {
        "total": len(results),
        "ok": sum(result.ok for result in results),
        "failed": [result.model_id for result in results if not result.ok],
        "rate_limited": [result.model_id for result in results if result.status == 429],
        "quota_blocked": [result.model_id for result in results if result.status == 402],
        "average_latency_ms": (
            sum(result.latency_ms for result in results) / len(results) if results else 0.0
        ),
    }


def round_robin(models: Sequence[str], offset: int) -> list[str]:
    """Rotate a sequence for fair probing across runs."""
    if not models:
        return []
    index = offset % len(models)
    return list(itertools.chain(models[index:], models[:index]))
