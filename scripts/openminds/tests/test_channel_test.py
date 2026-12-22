"""Tests for the notification channel test harness."""

from __future__ import annotations

import unittest

from scripts.openminds.channel_test import (
    list_channels,
    run_channel_tests,
    synthetic_event,
    validate_channels,
)
from scripts.openminds.notifications import Delivery


class Sender:
    def __init__(self, channel, status="sent"):
        self.channel = channel
        self.status = status
        self.events = []

    def send(self, event):
        self.events.append(event)
        return Delivery(self.channel, self.status, "detail")


class ChannelTestTests(unittest.TestCase):
    def test_synthetic_event_has_diagnostics(self) -> None:
        event = synthetic_event()
        self.assertEqual(event.http_status, 503)
        self.assertIn("Traceback", event.stack_trace)
        self.assertEqual(event.context["nested"]["phase"], "probe")

    def test_list_channels_is_complete(self) -> None:
        result = list_channels()
        self.assertEqual(result["count"], 36)
        self.assertEqual(result["channels"][0]["channel"], "bluesky")
        self.assertTrue(all(item["adapter"] != "unsupported" for item in result["channels"]))

    def test_validation(self) -> None:
        self.assertEqual(validate_channels(["email", "email", "slack"]), ["email", "slack"])
        with self.assertRaises(ValueError):
            validate_channels([])
        with self.assertRaises(ValueError):
            validate_channels(["unknown"])

    def test_all_requested_channels_must_send(self) -> None:
        email = Sender("email")
        slack = Sender("slack", "failed")
        result = run_channel_tests(
            ["slack", "email"], {}, senders={"email": email, "slack": slack}
        )
        self.assertFalse(result["ok"])
        self.assertEqual([item["channel"] for item in result["results"]], ["email", "slack"])
        self.assertEqual(len(email.events), 1)

    def test_success(self) -> None:
        result = run_channel_tests(
            ["email"], {}, senders={"email": Sender("email")}
        )
        self.assertTrue(result["ok"])


if __name__ == "__main__":
    unittest.main()
