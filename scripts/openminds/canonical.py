"""Canonical model-catalog snapshots, stamps, and deep diffs."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence


@dataclass(frozen=True)
class ModelChange:
    """Field-level change for one model."""

    model_id: str
    field: str
    before: Any
    after: Any


@dataclass(frozen=True)
class CatalogDiff:
    """Complete catalog diff by model ID."""

    added: tuple[dict[str, Any], ...] = ()
    removed: tuple[dict[str, Any], ...] = ()
    changed: tuple[ModelChange, ...] = field(default_factory=tuple)

    @property
    def empty(self) -> bool:
        return not (self.added or self.removed or self.changed)


def canonical_json(value: Any) -> str:
    """Return stable compact JSON for hashing and snapshots."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(value: str) -> str:
    """Return the lowercase SHA-256 hex digest of UTF-8 text."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def model_id(model: Mapping[str, Any]) -> str:
    """Return a model's required non-empty ID."""
    value = model.get("id")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("model object requires a non-empty string id")
    return value


def canonical_models(models: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Sort models by ID and return plain JSON-compatible dictionaries."""
    ordered = sorted((dict(model) for model in models), key=model_id)
    ids = [model_id(model) for model in ordered]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate model ID in catalog")
    return ordered


def model_stamp(model: Mapping[str, Any]) -> str:
    """Return a per-model SHA-256 stamp over its complete canonical object."""
    return sha256_text(canonical_json(dict(model)))


def stamped_models(models: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Return canonical models with their stamps."""
    return [
        {**model, "stamp_sha256": model_stamp(model)}
        for model in canonical_models(models)
    ]


def catalog_sha256(models: Sequence[Mapping[str, Any]]) -> str:
    """Return the catalog hash over sorted stamped models."""
    return sha256_text(canonical_json(stamped_models(models)))


def _walk(before: Any, after: Any, path: str) -> list[tuple[str, Any, Any]]:
    if type(before) is not type(after):
        return [(path, before, after)]
    if isinstance(before, dict):
        changes: list[tuple[str, Any, Any]] = []
        for key in sorted(set(before) | set(after)):
            child = f"{path}.{key}" if path else key
            if key not in before:
                changes.append((child, None, after[key]))
            elif key not in after:
                changes.append((child, before[key], None))
            else:
                changes.extend(_walk(before[key], after[key], child))
        return changes
    if isinstance(before, list):
        if before == after:
            return []
        return [(path, before, after)]
    return [] if before == after else [(path, before, after)]


def diff_catalogs(
    before: Sequence[Mapping[str, Any]], after: Sequence[Mapping[str, Any]]
) -> CatalogDiff:
    """Diff two catalogs by model ID and report field-level changes."""
    old = {model_id(model): dict(model) for model in canonical_models(before)}
    new = {model_id(model): dict(model) for model in canonical_models(after)}
    added = tuple(new[key] for key in sorted(set(new) - set(old)))
    removed = tuple(old[key] for key in sorted(set(old) - set(new)))
    changed: list[ModelChange] = []
    for key in sorted(set(old) & set(new)):
        for path, old_value, new_value in _walk(old[key], new[key], ""):
            changed.append(ModelChange(key, path, old_value, new_value))
    return CatalogDiff(added, removed, tuple(changed))
