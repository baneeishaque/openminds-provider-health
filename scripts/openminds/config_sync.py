"""Prepare OpenMinds provider configuration PRs from verified catalog data."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Protocol, Sequence

from .canonical import CatalogDiff, catalog_sha256, diff_catalogs
from .config_pr import DriftReport, branch_name, pr_body, pr_title
from .jsonc_edit import loads, replace_provider


class PullRequestClient(Protocol):
    """Minimal client contract used by the PR preparer."""

    def prepare_catalog_pr(
        self,
        *,
        path: str,
        branch: str,
        content: str,
        commit_message: str,
        pr_title: str,
        pr_body: str,
    ) -> dict[str, Any]:
        """Create or return the catalog PR."""


@dataclass(frozen=True)
class PreparedPr:
    """Result of a PR preparation attempt."""

    status: str
    catalog_sha256: str
    branch: str
    title: str
    body: str
    response: Mapping[str, Any] | None = None


def merge_provider_models(
    existing_provider: Mapping[str, Any],
    live_models: Sequence[Mapping[str, Any]],
    failed_models: Sequence[str] = (),
) -> dict[str, Any]:
    """Keep reviewed metadata for surviving IDs and add only canonical IDs."""
    existing_models = existing_provider.get("models", {})
    if not isinstance(existing_models, dict):
        raise ValueError("existing provider models must be an object")
    live_ids = [str(model["id"]) for model in live_models]
    if len(live_ids) != len(set(live_ids)):
        raise ValueError("duplicate live model ID")
    models = {
        model_id: copy.deepcopy(existing_models.get(model_id, {"name": model_id}))
        for model_id in live_ids
    }
    existing_blacklist = existing_provider.get("blacklist", [])
    blacklist = sorted(
        set(failed_models) | (set(existing_blacklist) & set(live_ids))
    )
    provider = copy.deepcopy(dict(existing_provider))
    provider["models"] = models
    if blacklist or "blacklist" in provider:
        provider["blacklist"] = blacklist
    return provider


def prepare_catalog_pr(
    *,
    client: PullRequestClient,
    config_path: Path,
    repo_path: str,
    provider_id: str,
    live_models: Sequence[Mapping[str, Any]],
    previous_models: Sequence[Mapping[str, Any]],
    failed_models: Sequence[str],
    protocol_diff: Mapping[str, Any],
    probe_summary: Mapping[str, Any],
    opencode_results: Sequence[Mapping[str, Any]],
    drift: DriftReport,
    base_url: str,
) -> PreparedPr:
    """Update one existing provider block and open a reviewed PR."""
    before_text = config_path.read_text()
    config = loads(before_text)
    provider = config.get("provider", {}).get(provider_id)
    if not isinstance(provider, dict):
        raise ValueError(f"provider not found in config: {provider_id}")
    updated = merge_provider_models(provider, live_models, failed_models)
    change = replace_provider(before_text, provider_id, updated)
    catalog_sha = catalog_sha256(live_models)
    diff: CatalogDiff = diff_catalogs(previous_models, live_models)
    title = pr_title(catalog_sha)
    branch = branch_name(catalog_sha)
    body = pr_body(
        catalog_sha=catalog_sha,
        diff=diff,
        protocol_diff=protocol_diff,
        probe_summary=probe_summary,
        opencode_results=opencode_results,
        drift=drift,
        base_url=base_url,
    )
    if not change.changed:
        return PreparedPr("no-change", catalog_sha, branch, title, body)
    response = client.prepare_catalog_pr(
        path=repo_path,
        branch=branch,
        content=change.after,
        commit_message=f"chore(openminds): sync verified model catalog\n\nCatalog: {catalog_sha}",
        pr_title=title,
        pr_body=body,
    )
    return PreparedPr("prepared", catalog_sha, branch, title, body, response)
