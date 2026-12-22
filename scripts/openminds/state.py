"""Atomic JSON snapshot storage."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .canonical import canonical_json


@dataclass
class HealthSnapshot:
    """Committed provider-health baseline."""

    schema_version: str = "1.0"
    catalog_sha256: str = ""
    models: list[dict[str, Any]] = field(default_factory=list)
    protocol_matrix: dict[str, str] = field(default_factory=dict)
    updated_at_ist: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_snapshot(path: Path) -> HealthSnapshot | None:
    """Load a snapshot, returning None when it does not exist."""
    if not path.exists():
        return None
    payload = json.loads(path.read_text())
    return HealthSnapshot(
        schema_version=str(payload.get("schema_version", "1.0")),
        catalog_sha256=str(payload.get("catalog_sha256", "")),
        models=list(payload.get("models", [])),
        protocol_matrix=dict(payload.get("protocol_matrix", {})),
        updated_at_ist=str(payload.get("updated_at_ist", "")),
    )


def write_snapshot(path: Path, snapshot: HealthSnapshot) -> None:
    """Atomically replace one snapshot with canonical JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = (path.stat().st_mode & 0o777) if path.exists() else 0o644
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(canonical_json(snapshot.as_dict()))
            stream.write("\n")
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
