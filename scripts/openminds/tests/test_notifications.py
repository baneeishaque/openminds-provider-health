"""Tests for notification rendering, registry, and dispatch."""

from __future__ import annotations

import unittest

from scripts.openminds.notifications import (
    CHANNEL_MAP,
    CHANNELS,
    Delivery,
    Dispatcher,
    NotificationEvent,
    PlaceholderSender,
    SmtpEmailSender,
    default_senders,
    render_event,
    render_full,
    webhook_payload,
)
from scripts.openminds.settings import ALL_CHANNELS


def event() -> NotificationEvent:
    return NotificationEvent(
        domain="availability",
        severity="critical",
        summary="All models unavailable",
        dedupe_key="openminds:availability:all",
        error_name="ProviderError",
        error_message="HTTP 500 upstream failed",
        http_status=500,
        error_code="upstream_failure",
        stack_trace="Traceback (most recent call last):\n  File \"x.py\", line 1\nProviderError",
        context={"model": "gpt-6.1-sol", "nested": {"attempt": 3}},
        metrics={"latency_ms": 900, "models_failed": 3},
        workflow_url="https://github.example/run/1",
        artifact_url="https://github.example/artifact/1",
        docs_url="https://openminds.one/docs",
        support_url="https://openminds.one/support",
        recovery="Retry after the reset; inspect the artifact.",
    )


class NotificationTests(unittest.TestCase):
    def test_registry_matches_settings_and_priorities(self) -> None:
        self.assertEqual({channel.name for channel in CHANNELS}, set(ALL_CHANNELS))
        self.assertEqual(CHANNEL_MAP["email"].priority, 0)
        self.assertEqual(CHANNEL_MAP["github-issue"].priority, 0)
        self.assertEqual(CHANNEL_MAP["x"].priority, 4)

    def test_full_render_contains_sanitized_error_context_and_links(self) -> None:
        text = render_full(event())
        self.assertIn("ProviderError: HTTP 500 upstream failed", text)
        self.assertIn("Stack trace:", text)
        self.assertIn('"attempt": 3', text)
        self.assertIn("https://openminds.one/docs", text)
        self.assertIn("Recovery:", text)

    def test_secret_values_are_redacted(self) -> None:
        risky = NotificationEvent(
            "test", "warning", "token issue", "k", error_message="Bearer sk-abcdefgh12345"
        )
        self.assertNotIn("sk-abcdefgh12345", render_full(risky))

    def test_short_channel_is_truncated(self) -> None:
        text = render_event(event(), CHANNEL_MAP["sms"])
        self.assertLessEqual(len(text), 160)
        self.assertNotIn("Traceback", text)

    def test_dispatcher_orders_and_isolates_failures(self) -> None:
        class Sender:
            def __init__(self, name, result):
                self.name = name
                self.result = result
                self.calls = []

            def send(self, item):
                self.calls.append(item)
                if isinstance(self.result, Exception):
                    raise self.result
                return Delivery(self.name, self.result)

        email = Sender("email", "sent")
        slack = Sender("slack", RuntimeError("boom"))
        issue = Sender("github-issue", "sent")
        results = Dispatcher({"email": email, "slack": slack, "github-issue": issue}).dispatch(
            event(), ["slack", "email", "github-issue"]
        )
        self.assertEqual([result.channel for result in results], ["email", "github-issue", "slack"])
        self.assertEqual(results[-1].status, "failed")
        self.assertEqual(len(email.calls), 1)

    def test_placeholder_is_explicit(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "OPENMINDS_SLACK_WEBHOOK"):
            PlaceholderSender(CHANNEL_MAP["slack"]).send(event())

    def test_webhook_payload_shapes(self) -> None:
        self.assertIn("embeds", webhook_payload(CHANNEL_MAP["discord"], event()))
        self.assertEqual(webhook_payload(CHANNEL_MAP["feishu"], event())["msg_type"], "text")
        self.assertEqual(webhook_payload(CHANNEL_MAP["dingtalk"], event())["msgtype"], "markdown")
        self.assertEqual(webhook_payload(CHANNEL_MAP["wecom"], event())["msgtype"], "markdown")
        self.assertIn("event", webhook_payload(CHANNEL_MAP["home-assistant"], event()))
        self.assertIn("text", webhook_payload(CHANNEL_MAP["slack"], event()))

    def test_default_senders_cover_every_channel(self) -> None:
        senders = default_senders({})
        self.assertEqual(set(senders), set(ALL_CHANNELS))
        self.assertIsInstance(senders["email"], PlaceholderSender)
        configured = default_senders({"SMTP_HOST": "h", "SMTP_FROM": "a@b", "SMTP_TO": "c@d"})
        self.assertIsInstance(configured["email"], SmtpEmailSender)


if __name__ == "__main__":
    unittest.main()
