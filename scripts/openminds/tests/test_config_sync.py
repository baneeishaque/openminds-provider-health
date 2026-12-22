"""Tests for provider configuration PR preparation."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from scripts.openminds.config_pr import DriftReport
from scripts.openminds.config_sync import merge_provider_models, prepare_catalog_pr
from scripts.openminds.jsonc_edit import loads

BASE = Path(os.environ.get("TEST_ARTIFACT_DIR", ".")).resolve()

CONFIG = """{
  "provider": {
    "openminds": {
      "id": "openminds",
      "name": "OpenMinds",
      "models": {
        "a": {
          "name": "A",
        },
      },
      "blacklist": [],
    },
  },
}
"""


class FakeClient:
    def __init__(self):
        self.calls = []

    def prepare_catalog_pr(self, **kwargs):
        self.calls.append(kwargs)
        return {"number": 7, "html_url": "https://example.test/pr/7"}


class ConfigSyncTests(unittest.TestCase):
    def test_merge_preserves_known_metadata_and_bounds_blacklist(self) -> None:
        provider = merge_provider_models(
            {"models": {"a": {"name": "A", "limit": "kept"}}, "blacklist": ["a", "old"]},
            [{"id": "a"}, {"id": "b"}],
            failed_models=["b"],
        )
        self.assertEqual(provider["models"]["a"]["limit"], "kept")
        self.assertEqual(provider["models"]["b"], {"name": "b"})
        self.assertEqual(provider["blacklist"], ["a", "b"])

    def test_prepare_catalog_pr_updates_only_provider(self) -> None:
        with tempfile.TemporaryDirectory(dir=BASE) as directory:
            path = Path(directory) / "opencode.json"
            path.write_text(CONFIG)
            client = FakeClient()
            result = prepare_catalog_pr(
                client=client,
                config_path=path,
                repo_path="opencode/config/opencode.json",
                provider_id="openminds",
                live_models=[{"id": "a"}, {"id": "b"}],
                previous_models=[{"id": "a"}],
                failed_models=[],
                protocol_diff={},
                probe_summary={"ok": 2, "total": 2},
                opencode_results=[{"name": "empty", "ok": True}],
                drift=DriftReport(),
                base_url="https://openminds.one/v1",
            )
            self.assertEqual(result.status, "prepared")
            self.assertEqual(result.response["number"], 7)
            call = client.calls[0]
            self.assertEqual(call["path"], "opencode/config/opencode.json")
            updated = loads(call["content"])
            self.assertEqual(set(updated["provider"]["openminds"]["models"]), {"a", "b"})
            self.assertIn("openminds", call["pr_title"])
            self.assertIn("never auto-merged", call["pr_body"])

    def test_missing_provider_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(dir=BASE) as directory:
            path = Path(directory) / "opencode.json"
            path.write_text('{"provider": {}}')
            with self.assertRaisesRegex(ValueError, "provider not found"):
                prepare_catalog_pr(
                    client=FakeClient(),
                    config_path=path,
                    repo_path="p",
                    provider_id="openminds",
                    live_models=[{"id": "a"}],
                    previous_models=[],
                    failed_models=[],
                    protocol_diff={},
                    probe_summary={},
                    opencode_results=[],
                    drift=DriftReport(),
                    base_url="u",
                )


if __name__ == "__main__":
    unittest.main()
