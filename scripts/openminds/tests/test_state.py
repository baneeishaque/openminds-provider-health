"""Tests for atomic snapshot storage."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from scripts.openminds.state import HealthSnapshot, load_snapshot, write_snapshot

BASE = Path(os.environ.get("TEST_ARTIFACT_DIR", ".")).resolve()


class StateTests(unittest.TestCase):
    def test_missing_snapshot_is_none(self) -> None:
        with tempfile.TemporaryDirectory(dir=BASE) as directory:
            self.assertIsNone(load_snapshot(Path(directory) / "missing.json"))

    def test_round_trip_is_canonical(self) -> None:
        with tempfile.TemporaryDirectory(dir=BASE) as directory:
            path = Path(directory) / "state" / "snapshot.json"
            write_snapshot(
                path,
                HealthSnapshot(
                    catalog_sha256="abc",
                    models=[{"id": "b"}, {"id": "a"}],
                    protocol_matrix={"responses": "supported"},
                    updated_at_ist="2026-12-23 00:00 IST",
                ),
            )
            loaded = load_snapshot(path)
            self.assertEqual(loaded.catalog_sha256, "abc")
            self.assertEqual(loaded.protocol_matrix["responses"], "supported")
            payload = json.loads(path.read_text())
            self.assertEqual(payload["models"], [{"id": "b"}, {"id": "a"}])

    def test_atomic_overwrite_preserves_mode(self) -> None:
        with tempfile.TemporaryDirectory(dir=BASE) as directory:
            path = Path(directory) / "snapshot.json"
            path.write_text("{}")
            path.chmod(0o640)
            write_snapshot(path, HealthSnapshot(catalog_sha256="new"))
            self.assertEqual(path.stat().st_mode & 0o777, 0o640)
            self.assertEqual(load_snapshot(path).catalog_sha256, "new")


if __name__ == "__main__":
    unittest.main()
