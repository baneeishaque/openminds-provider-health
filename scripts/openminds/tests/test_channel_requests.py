"""Tests for platform-shaped notification requests."""

from __future__ import annotations

import json
import unittest
import urllib.parse

from scripts.openminds.channel_requests import (
    RequestSender,
    SequenceSender,
    build_request,
    sender_for,
)
from scripts.openminds.notifications import CHANNEL_MAP, ChannelNotConfigured, NotificationEvent


def event() -> NotificationEvent:
    return NotificationEvent(
        "availability",
        "critical",
        "All models unavailable",
        "openminds:all",
        error_message="HTTP 500 upstream",
        http_status=500,
        model="gpt-6.1-sol",
    )


class ChannelRequestTests(unittest.TestCase):
    def test_telegram_request(self) -> None:
        token = "123456:abcdefghijklmnop"
        request = build_request(
            CHANNEL_MAP["telegram"], event(), {"TELEGRAM_BOT_TOKEN": token, "TELEGRAM_CHAT_ID": "1"}
        )
        payload = json.loads(request.body)
        self.assertTrue(request.url.endswith(f"/bot{token}/sendMessage"))
        self.assertEqual(payload["chat_id"], "1")
        self.assertIn("All models unavailable", payload["text"])
        self.assertNotIn(token, repr(request))

    def test_matrix_request(self) -> None:
        request = build_request(
            CHANNEL_MAP["matrix"],
            event(),
            {"MATRIX_HOMESERVER": "https://m.test", "MATRIX_ACCESS_TOKEN": "tok", "MATRIX_ROOM_ID": "!r:test"},
        )
        self.assertEqual(request.method, "PUT")
        self.assertIn("/rooms/%21r%3Atest/send/m.room.message/", request.url)
        self.assertEqual(request.headers["Authorization"], "Bearer tok")

    def test_zulip_form_request(self) -> None:
        request = build_request(
            CHANNEL_MAP["zulip"],
            event(),
            {"ZULIP_SITE": "https://z.test", "ZULIP_EMAIL": "a@b", "ZULIP_API_KEY": "k", "ZULIP_STREAM": "alerts"},
        )
        form = urllib.parse.parse_qs(request.body.decode())
        self.assertEqual(form["to"], ["alerts"])
        self.assertIn("All models unavailable", form["content"][0])

    def test_pushover_priority(self) -> None:
        request = build_request(
            CHANNEL_MAP["pushover"], event(), {"PUSHOVER_TOKEN": "t", "PUSHOVER_USER": "u"}
        )
        form = urllib.parse.parse_qs(request.body.decode())
        self.assertEqual(form["priority"], ["2"])

    def test_pagerduty_and_opsgenie(self) -> None:
        pager = build_request(CHANNEL_MAP["pagerduty"], event(), {"PAGERDUTY_ROUTING_KEY": "r"})
        self.assertEqual(json.loads(pager.body)["dedup_key"], "openminds:all")
        ops = build_request(CHANNEL_MAP["opsgenie"], event(), {"OPSGENIE_API_KEY": "k"})
        self.assertEqual(ops.headers["Authorization"], "GenieKey k")
        self.assertEqual(json.loads(ops.body)["priority"], "P1")

    def test_missing_credentials_raise(self) -> None:
        with self.assertRaises(ChannelNotConfigured):
            build_request(CHANNEL_MAP["telegram"], event(), {})

    def test_whatsapp_request(self) -> None:
        request = build_request(
            CHANNEL_MAP["whatsapp"],
            event(),
            {"WHATSAPP_TOKEN": "wa-token", "WHATSAPP_PHONE_ID": "phone", "WHATSAPP_TO": "123"},
        )
        payload = json.loads(request.body)
        self.assertEqual(request.url, "https://graph.facebook.com/v23.0/phone/messages")
        self.assertEqual(request.headers["Authorization"], "Bearer wa-token")
        self.assertEqual(payload["messaging_product"], "whatsapp")
        self.assertEqual(payload["to"], "123")

    def test_x_request_is_bounded(self) -> None:
        request = build_request(CHANNEL_MAP["x"], event(), {"X_BEARER_TOKEN": "x-token"})
        self.assertLessEqual(len(json.loads(request.body)["text"]), 280)

    def test_mastodon_and_meta_requests(self) -> None:
        mastodon = build_request(
            CHANNEL_MAP["mastodon"],
            event(),
            {"MASTODON_BASE_URL": "https://m.test", "MASTODON_TOKEN": "m-token"},
        )
        self.assertEqual(mastodon.url, "https://m.test/api/v1/statuses")
        facebook = build_request(
            CHANNEL_MAP["facebook"],
            event(),
            {"META_PAGE_TOKEN": "page-token", "META_PAGE_ID": "page"},
        )
        self.assertIn("access_token=page-token", facebook.body.decode())
        messenger = build_request(
            CHANNEL_MAP["messenger"],
            event(),
            {"META_PAGE_TOKEN": "page-token", "MESSENGER_RECIPIENT": "user"},
        )
        self.assertNotIn("page-token", repr(messenger))
        self.assertIn("page-token", messenger.body.decode())

    def test_multi_step_or_media_channels_are_placeholders(self) -> None:
        self.assertIsNone(build_request(CHANNEL_MAP["instagram"], event(), {"META_PAGE_TOKEN": "t", "INSTAGRAM_ACCOUNT_ID": "i"}))
        self.assertIsNone(build_request(CHANNEL_MAP["threads"], event(), {"THREADS_TOKEN": "t", "THREADS_USER_ID": "u"}))
        self.assertIsNone(sender_for(CHANNEL_MAP["instagram"], {"META_PAGE_TOKEN": "t", "INSTAGRAM_ACCOUNT_ID": "i"}))

    def test_instagram_sequence_requires_media_and_publishes(self) -> None:
        bodies = []

        class Response:
            status = 200

            def __init__(self, payload):
                self.payload = payload

            def read(self):
                return json.dumps(self.payload).encode()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        responses = [Response({"id": "container"}), Response({"id": "published"})]

        def opener(request, timeout):
            bodies.append(request.data.decode())
            return responses.pop(0)

        sender = sender_for(
            CHANNEL_MAP["instagram"],
            {
                "META_PAGE_TOKEN": "t",
                "INSTAGRAM_ACCOUNT_ID": "i",
                "INSTAGRAM_IMAGE_URL": "https://example.test/image.png",
            },
        )
        self.assertIsInstance(sender, SequenceSender)
        sender.opener = opener
        result = sender.send(event())
        self.assertEqual(result.status, "sent")
        self.assertIn("image_url=https%3A%2F%2Fexample.test%2Fimage.png", bodies[0])
        self.assertIn("creation_id=container", bodies[1])

    def test_bluesky_sequence_uses_access_and_did(self) -> None:
        requests = []

        class Response:
            status = 200

            def __init__(self, payload):
                self.payload = payload

            def read(self):
                return json.dumps(self.payload).encode()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        responses = [
            Response({"accessJwt": "access-jwt", "did": "did:plc:test"}),
            Response({"uri": "at://post", "cid": "cid"}),
        ]

        def opener(request, timeout):
            requests.append(request)
            return responses.pop(0)

        sender = sender_for(
            CHANNEL_MAP["bluesky"],
            {"BLUESKY_HANDLE": "me.test", "BLUESKY_APP_PASSWORD": "app-pass"},
        )
        self.assertIsInstance(sender, SequenceSender)
        sender.opener = opener
        result = sender.send(event())
        self.assertEqual(result.status, "sent")
        self.assertEqual(requests[1].headers["Authorization"], "Bearer access-jwt")
        self.assertIn(b'"repo": "did:plc:test"', requests[1].data)

    def test_threads_sequence_uses_previous_id(self) -> None:
        bodies = []

        class Response:
            status = 200

            def __init__(self, payload):
                self.payload = payload

            def read(self):
                return json.dumps(self.payload).encode()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        responses = [Response({"id": "container"}), Response({"id": "published"})]

        def opener(request, timeout):
            bodies.append(request.data.decode())
            return responses.pop(0)

        sender = sender_for(
            CHANNEL_MAP["threads"], {"THREADS_TOKEN": "t", "THREADS_USER_ID": "u"}
        )
        self.assertIsInstance(sender, SequenceSender)
        sender.opener = opener
        result = sender.send(event())
        self.assertEqual(result.status, "sent")
        self.assertEqual(result.detail, "steps=2")
        self.assertIn("creation_id=container", bodies[1])

    def test_ticket_and_database_sinks(self) -> None:
        jira = build_request(
            CHANNEL_MAP["jira"],
            event(),
            {
                "JIRA_BASE_URL": "https://jira.test",
                "JIRA_EMAIL": "a@b",
                "JIRA_TOKEN": "token",
                "JIRA_PROJECT": "OPS",
            },
        )
        self.assertEqual(jira.url, "https://jira.test/rest/api/3/issue")
        self.assertTrue(jira.headers["Authorization"].startswith("Basic "))
        self.assertEqual(json.loads(jira.body)["fields"]["project"]["key"], "OPS")

        linear = build_request(
            CHANNEL_MAP["linear"], event(), {"LINEAR_API_KEY": "lin", "LINEAR_TEAM_ID": "team"}
        )
        self.assertEqual(linear.headers["Authorization"], "lin")
        self.assertEqual(json.loads(linear.body)["variables"]["teamId"], "team")

        notion = build_request(
            CHANNEL_MAP["notion"], event(), {"NOTION_TOKEN": "n", "NOTION_DATABASE_ID": "db"}
        )
        self.assertEqual(notion.headers["Notion-Version"], "2022-06-28")
        self.assertEqual(json.loads(notion.body)["parent"]["database_id"], "db")

        sheets = build_request(
            CHANNEL_MAP["google-sheets"],
            event(),
            {"GOOGLE_ACCESS_TOKEN": "g", "GOOGLE_SHEET_ID": "sheet"},
        )
        self.assertIn("/spreadsheets/sheet/values/Sheet1%21A1:append", sheets.url)
        self.assertEqual(json.loads(sheets.body)["values"][0][1], "critical")

    def test_sender_for_requires_complete_env(self) -> None:
        self.assertIsNone(sender_for(CHANNEL_MAP["telegram"], {"TELEGRAM_BOT_TOKEN": "x"}))
        sender = sender_for(
            CHANNEL_MAP["telegram"], {"TELEGRAM_BOT_TOKEN": "x", "TELEGRAM_CHAT_ID": "1"}
        )
        self.assertIsInstance(sender, RequestSender)

    def test_request_sender_uses_live_event_and_reports(self) -> None:
        captured = {}

        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def opener(request, timeout):
            captured["body"] = request.data
            captured["timeout"] = timeout
            return Response()

        sender = RequestSender(
            CHANNEL_MAP["telegram"],
            {"TELEGRAM_BOT_TOKEN": "x", "TELEGRAM_CHAT_ID": "1"},
            opener=opener,
        )
        result = sender.send(event())
        self.assertEqual(result.status, "sent")
        self.assertIn(b"All models unavailable", captured["body"])
        self.assertEqual(captured["timeout"], 30.0)

    def test_request_sender_redacts_errors(self) -> None:
        def opener(request, timeout):
            raise RuntimeError("failed with sk-abcdefgh12345")

        sender = RequestSender(
            CHANNEL_MAP["telegram"],
            {"TELEGRAM_BOT_TOKEN": "x", "TELEGRAM_CHAT_ID": "1"},
            opener=opener,
        )
        result = sender.send(event())
        self.assertEqual(result.status, "failed")
        self.assertNotIn("sk-abcdefgh12345", result.detail)


if __name__ == "__main__":
    unittest.main()
