"""Configuration drift detection and catalog PR text."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

from .canonical import CatalogDiff


@dataclass(frozen=True)
class DriftReport:
    """Differences between provider truth and local OpenCode configuration."""

    visible_not_live: tuple[str, ...] = ()
    live_not_visible: tuple[str, ...] = ()
    stale_blacklist: tuple[str, ...] = ()
    missing_auth: bool = False
    missing_ledger: bool = False
    provider_disabled: bool = False

    @property
    def has_drift(self) -> bool:
        return bool(
            self.visible_not_live
            or self.live_not_visible
            or self.stale_blacklist
            or self.missing_auth
            or self.missing_ledger
            or self.provider_disabled
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "visible_not_live": list(self.visible_not_live),
            "live_not_visible": list(self.live_not_visible),
            "stale_blacklist": list(self.stale_blacklist),
            "missing_auth": self.missing_auth,
            "missing_ledger": self.missing_ledger,
            "provider_disabled": self.provider_disabled,
        }


def detect_drift(
    *,
    live_models: Iterable[str],
    visible_models: Iterable[str],
    blacklist: Iterable[str],
    auth_providers: Iterable[str],
    ledger_labels: Iterable[str],
    provider_id: str,
    provider_disabled: bool,
) -> DriftReport:
    """Compare canonical provider IDs with local configuration state."""
    live = set(live_models)
    visible = set(visible_models)
    blacklisted = set(blacklist)
    return DriftReport(
        visible_not_live=tuple(sorted(visible - live)),
        live_not_visible=tuple(sorted(live - visible)),
        stale_blacklist=tuple(sorted(blacklisted - live)),
        missing_auth=provider_id not in set(auth_providers),
        missing_ledger=not any(provider_id.lower() in label.lower() for label in ledger_labels),
        provider_disabled=provider_disabled,
    )


def branch_name(catalog_sha: str) -> str:
    """Return the deterministic automation branch name."""
    return f"automation/openminds-catalog-{catalog_sha[:12]}"


def pr_title(catalog_sha: str) -> str:
    """Return the catalog-sync PR title."""
    return f"chore(openminds): sync verified model catalog ({catalog_sha[:12]})"


def pr_body(
    *,
    catalog_sha: str,
    diff: CatalogDiff,
    protocol_diff: Mapping[str, Any],
    probe_summary: Mapping[str, Any],
    opencode_results: Sequence[Mapping[str, Any]],
    drift: DriftReport,
    base_url: str,
) -> str:
    """Render a reviewable PR body with evidence and explicit limits."""
    lines = [
        "## OpenMinds model catalog sync",
        "",
        f"- Catalog SHA-256: `{catalog_sha}`",
        f"- Provider API: {base_url}",
        f"- Models added: {len(diff.added)}",
        f"- Models removed: {len(diff.removed)}",
        f"- Field changes: {len(diff.changed)}",
        "",
        "### Added",
        *[f"- `{model['id']}`" for model in diff.added],
        "",
        "### Removed",
        *[f"- `{model['id']}`" for model in diff.removed],
        "",
        "### Changed",
        *[f"- `{change.model_id}` `{change.field}`" for change in diff.changed],
        "",
        "### Protocol matrix changes",
        "```json",
        __import__("json").dumps(dict(protocol_diff), indent=2, sort_keys=True),
        "```",
        "",
        "### Probe summary",
        "```json",
        __import__("json").dumps(dict(probe_summary), indent=2, sort_keys=True),
        "```",
        "",
        "### OpenCode smoke tests",
        *[
            f"- {item.get('name')}: {'PASS' if item.get('ok') else 'FAIL'} (exit {item.get('exit_code')})"
            for item in opencode_results
        ],
        "",
        "### Configuration drift",
        "```json",
        __import__("json").dumps(drift.as_dict(), indent=2, sort_keys=True),
        "```",
        "",
        "### Guardrails",
        "- Only models present in the canonical `/v1/models` response are handled.",
        "- Unusable models are blacklisted rather than silently dropped.",
        "- No model is enabled without a passing probe.",
        "- This PR is never auto-merged.",
    ]
    return "\n".join(lines) + "\n"
