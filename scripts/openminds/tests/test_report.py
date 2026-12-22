"""Tests for redacted report rendering."""

from __future__ import annotations

import unittest

from scripts.openminds.balance import BalanceSnapshot
from scripts.openminds.canonical import CatalogDiff
from scripts.openminds.config_pr import DriftReport
from scripts.openminds.health import HealthReport
from scripts.openminds.notifications import Delivery, NotificationEvent
from scripts.openminds.report import report_payload, summary_markdown
from scripts.openminds.state import HealthSnapshot


def report() -> HealthReport:
    event = NotificationEvent(
        "availability",
        "critical",
        "All models unavailable",
        "openminds:all",
        error_message="Bearer sk-abcdefgh12345 upstream failed",
        context={"api_key": "secret", "model": "gpt-6.1-sol"},
        http_status=500,
    )
    return HealthReport(
        balance=BalanceSnapshot(10.0, 0.0, "active", "user"),
        catalog_sha256="a" * 64,
        catalog_diff=CatalogDiff(),
        protocol_matrix={"responses": "supported"},
        protocol_diff={},
        probe_summary={"ok": 0, "total": 1},
        opencode_results=({"name": "empty", "ok": False},),
        drift=DriftReport(),
        event=event,
        deliveries=(Delivery("email", "sent", "ok"),),
        snapshot=HealthSnapshot(catalog_sha256="a" * 64),
    )


class ReportTests(unittest.TestCase):
    def test_payload_and_summary_are_redacted(self) -> None:
        sample = report()
        payload = report_payload(sample)
        summary = summary_markdown(sample)
        self.assertEqual(payload["severity"], "critical")
        self.assertEqual(payload["deliveries"][0]["channel"], "email")
        self.assertIn("OpenMinds provider health", summary)
        self.assertIn("empty", summary)
        self.assertNotIn("sk-abcdefgh12345", summary)
        self.assertNotIn("secret", summary)
        self.assertFalse(payload["ok"])


if __name__ == "__main__":
    unittest.main()
