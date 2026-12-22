"""End-to-end health-check orchestration with injected side effects."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Mapping, Sequence
from zoneinfo import ZoneInfo

from .api import JsonApi
from .availability import ProbeResult, select_models, summarize
from .balance import BalanceSnapshot, SessionStore, read_balance
from .canonical import CatalogDiff, catalog_sha256, canonical_models, diff_catalogs
from .config_pr import DriftReport, detect_drift
from .notifications import Delivery, NotificationEvent
from .protocol_matrix import DEFAULT_PROTOCOLS, ProtocolSpec, build_matrix, matrix_diff
from .state import HealthSnapshot

IST = ZoneInfo("Asia/Kolkata")


class HealthError(RuntimeError):
    """A required health-check step failed."""


@dataclass(frozen=True)
class LocalConfigState:
    """Local OpenCode state used for drift checks."""

    visible_models: frozenset[str] = frozenset()
    blacklist: frozenset[str] = frozenset()
    auth_providers: frozenset[str] = frozenset()
    ledger_labels: tuple[str, ...] = ()
    provider_disabled: bool = False


@dataclass(frozen=True)
class HealthDependencies:
    """All external effects injected for deterministic testing."""

    api: JsonApi
    api_key: str
    session_store: SessionStore
    protocol_probe: Callable[[ProtocolSpec], tuple[int, str]]
    model_probe: Callable[[str], ProbeResult]
    opencode_runner: Callable[[], Sequence[Mapping[str, Any]]]
    notifier: Callable[[NotificationEvent, list[str]], Sequence[Delivery]]
    local_state: LocalConfigState
    previous: HealthSnapshot | None = None
    warn_balance: float = 50.0
    critical_balance: float = 20.0
    max_model_calls: int = 6
    channels: tuple[str, ...] = ()
    provider_id: str = "openminds"
    base_url: str = "https://openminds.one/v1"
    now: Callable[[], datetime] = lambda: datetime.now(IST)


@dataclass(frozen=True)
class HealthReport:
    """Complete redacted result of one run."""

    balance: BalanceSnapshot
    catalog_sha256: str
    catalog_diff: CatalogDiff
    protocol_matrix: dict[str, str]
    protocol_diff: dict[str, Any]
    probe_summary: dict[str, Any]
    opencode_results: tuple[Mapping[str, Any], ...]
    drift: DriftReport
    event: NotificationEvent
    deliveries: tuple[Delivery, ...]
    snapshot: HealthSnapshot

    @property
    def ok(self) -> bool:
        return self.event.severity != "critical"


def _severity(
    *,
    balance: BalanceSnapshot,
    warn: float,
    critical: float,
    catalog_diff: CatalogDiff,
    protocol_diff: Mapping[str, Any],
    probes: Mapping[str, Any],
    opencode: Sequence[Mapping[str, Any]],
    drift: DriftReport,
) -> str:
    if balance.below(critical):
        return "critical"
    if probes.get("total") and probes.get("ok") == 0:
        return "critical"
    if any(not item.get("ok", False) for item in opencode):
        return "critical"
    if (
        balance.below(warn)
        or not catalog_diff.empty
        or protocol_diff
        or drift.has_drift
        or probes.get("failed")
    ):
        return "warning"
    return "info"


def _summary(
    *, severity: str, balance: BalanceSnapshot, catalog_diff: CatalogDiff, probes: Mapping[str, Any]
) -> str:
    parts = [f"OpenMinds health {severity}", f"balance=${balance.balance:.6f}"]
    if not catalog_diff.empty:
        parts.append(
            f"catalog +{len(catalog_diff.added)}/-{len(catalog_diff.removed)}/"
            f"~{len(catalog_diff.changed)}"
        )
    if probes.get("failed"):
        parts.append(f"failed models={len(probes['failed'])}")
    return "; ".join(parts)


def run_health_check(deps: HealthDependencies) -> HealthReport:
    """Run one complete check; every side effect is injected."""
    balance = read_balance(deps.api, deps.session_store)
    response = deps.api.get(
        "/v1/models", headers={"Authorization": f"Bearer {deps.api_key}"}
    )
    if response.status != 200:
        raise HealthError(f"model catalog failed: {response.diagnostic()}")
    payload = response.json()
    raw_models = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(raw_models, list) or not raw_models:
        raise HealthError("model catalog is empty or malformed")
    models = canonical_models(raw_models)
    catalog_sha = catalog_sha256(models)
    previous_models = deps.previous.models if deps.previous else []
    catalog_diff = diff_catalogs(previous_models, models)

    protocol_matrix = build_matrix(DEFAULT_PROTOCOLS, deps.protocol_probe)
    protocol_diff = matrix_diff(
        deps.previous.protocol_matrix if deps.previous else {}, protocol_matrix
    )

    ids = [str(model["id"]) for model in models]
    changed = [
        model["id"] for model in catalog_diff.added
    ] + [change.model_id for change in catalog_diff.changed]
    selected = select_models(ids, changed=changed, max_calls=deps.max_model_calls)
    probe_results: list[ProbeResult] = []
    for model_id in selected:
        try:
            probe_results.append(deps.model_probe(model_id))
        except Exception as error:
            probe_results.append(
                ProbeResult(model_id, 0, False, 0.0, error_code=type(error).__name__)
            )
    probes = summarize(probe_results)

    opencode_results = tuple(deps.opencode_runner())
    drift = detect_drift(
        live_models=ids,
        visible_models=deps.local_state.visible_models,
        blacklist=deps.local_state.blacklist,
        auth_providers=deps.local_state.auth_providers,
        ledger_labels=deps.local_state.ledger_labels,
        provider_id=deps.provider_id,
        provider_disabled=deps.local_state.provider_disabled,
    )
    severity = _severity(
        balance=balance,
        warn=deps.warn_balance,
        critical=deps.critical_balance,
        catalog_diff=catalog_diff,
        protocol_diff=protocol_diff,
        probes=probes,
        opencode=opencode_results,
        drift=drift,
    )
    event = NotificationEvent(
        domain="availability" if probes.get("failed") else "catalog",
        severity=severity,
        summary=_summary(
            severity=severity, balance=balance, catalog_diff=catalog_diff, probes=probes
        ),
        dedupe_key=f"openminds:{severity}:{catalog_sha[:12]}",
        error_name="HealthCheck" if severity != "info" else "",
        error_message="; ".join(
            [
                *[f"failed model {model}" for model in probes.get("failed", [])],
                *[
                    f"opencode {item.get('name')} failed"
                    for item in opencode_results
                    if not item.get("ok", False)
                ],
            ]
        ),
        http_status=None,
        context={
            "catalog_sha256": catalog_sha,
            "drift": drift.as_dict(),
            "balance": balance.as_dict(),
        },
        metrics=probes,
        model=None,
        endpoint=deps.base_url,
        docs_url="https://openminds.one",
        recovery="Inspect the run artifact and the provider dashboard.",
    )
    deliveries = tuple(deps.notifier(event, list(deps.channels)))
    snapshot = HealthSnapshot(
        catalog_sha256=catalog_sha,
        models=models,
        protocol_matrix=protocol_matrix,
        updated_at_ist=deps.now().strftime("%Y-%m-%d %H:%M IST"),
    )
    return HealthReport(
        balance=balance,
        catalog_sha256=catalog_sha,
        catalog_diff=catalog_diff,
        protocol_matrix=protocol_matrix,
        protocol_diff=protocol_diff,
        probe_summary=probes,
        opencode_results=opencode_results,
        drift=drift,
        event=event,
        deliveries=deliveries,
        snapshot=snapshot,
    )
