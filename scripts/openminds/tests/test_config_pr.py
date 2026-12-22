"""Tests for configuration drift and PR text."""

from __future__ import annotations

import unittest

from scripts.openminds.canonical import diff_catalogs
from scripts.openminds.config_pr import branch_name, detect_drift, pr_body, pr_title


class ConfigPrTests(unittest.TestCase):
    def test_drift_detection(self) -> None:
        report = detect_drift(
            live_models=["a", "b"],
            visible_models=["b", "c"],
            blacklist=["b", "old"],
            auth_providers=[],
            ledger_labels=["Other"],
            provider_id="openminds",
            provider_disabled=True,
        )
        self.assertEqual(report.visible_not_live, ("c",))
        self.assertEqual(report.live_not_visible, ("a",))
        self.assertEqual(report.stale_blacklist, ("old",))
        self.assertTrue(report.missing_auth)
        self.assertTrue(report.missing_ledger)
        self.assertTrue(report.provider_disabled)
        self.assertTrue(report.has_drift)

    def test_clean_drift(self) -> None:
        report = detect_drift(
            live_models=["a"],
            visible_models=["a"],
            blacklist=[],
            auth_providers=["openminds"],
            ledger_labels=["OpenMinds key"],
            provider_id="openminds",
            provider_disabled=False,
        )
        self.assertFalse(report.has_drift)

    def test_branch_and_title_are_kebab_and_bounded(self) -> None:
        sha = "a" * 64
        self.assertEqual(branch_name(sha), "automation/openminds-catalog-aaaaaaaaaaaa")
        self.assertIn("(aaaaaaaaaaaa)", pr_title(sha))

    def test_pr_body_contains_evidence_and_guardrails(self) -> None:
        sha = "b" * 64
        diff = diff_catalogs([{"id": "a"}], [{"id": "b"}])
        body = pr_body(
            catalog_sha=sha,
            diff=diff,
            protocol_diff={"responses": {"before": "supported", "after": "auth_required"}},
            probe_summary={"ok": 1, "failed": []},
            opencode_results=[{"name": "empty", "ok": True, "exit_code": 0}],
            drift=detect_drift(
                live_models=["b"], visible_models=["b"], blacklist=[], auth_providers=["openminds"],
                ledger_labels=["OpenMinds key"], provider_id="openminds", provider_disabled=False,
            ),
            base_url="https://openminds.one/v1",
        )
        self.assertIn(sha, body)
        self.assertIn("`b`", body)
        self.assertIn("never auto-merged", body)
        self.assertIn("empty: PASS", body)


if __name__ == "__main__":
    unittest.main()
