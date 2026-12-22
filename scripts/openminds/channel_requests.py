"""Platform-shaped notification requests for token and messaging channels."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from .notifications import Channel, NotificationEvent, render_event, render_full
from .redaction import redact_string


@dataclass(frozen=True)
class Request:
    """One outbound HTTP request; headers never appear in repr."""

    method: str
    url: str
    headers: dict[str, str] = field(repr=False)
    body: bytes = field(repr=False)

    def __repr__(self) -> str:
        return (
            f"Request(method={self.method!r}, url={redact_string(self.url)!r}, "
            f"header_names={sorted(self.headers)!r}, body_bytes={len(self.body)})"
        )

    def describe(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "url": redact_string(self.url),
            "header_names": sorted(self.headers),
            "body_bytes": len(self.body),
        }


def _require(env: Mapping[str, str], *names: str) -> list[str]:
    missing = [name for name in names if not env.get(name)]
    if missing:
        from .notifications import ChannelNotConfigured

        raise ChannelNotConfigured(f"missing credentials: {', '.join(missing)}")
    return [env[name] for name in names]


def _json(method: str, url: str, headers: dict[str, str], payload: Any) -> Request:
    return Request(
        method,
        url,
        {"Content-Type": "application/json", **headers},
        json.dumps(payload).encode(),
    )


def build_request(
    channel: Channel, event: NotificationEvent, env: Mapping[str, str]
) -> Request | None:
    """Return a platform-shaped request, or None when the channel is a placeholder."""
    text = render_event(event, channel)
    name = channel.name
    if name == "telegram":
        token, chat = _require(env, "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
        return _json(
            "POST",
            f"https://api.telegram.org/bot{token}/sendMessage",
            {},
            {"chat_id": chat, "text": text, "disable_web_page_preview": True},
        )
    if name == "matrix":
        homeserver, token, room = _require(env, "MATRIX_HOMESERVER", "MATRIX_ACCESS_TOKEN", "MATRIX_ROOM_ID")
        txn = str(abs(hash(event.dedupe_key)))
        return _json(
            "PUT",
            f"{homeserver.rstrip('/')}/_matrix/client/v3/rooms/{urllib.parse.quote(room, safe='')}/send/m.room.message/{txn}",
            {"Authorization": f"Bearer {token}"},
            {"msgtype": "m.text", "body": text},
        )
    if name == "zulip":
        site, email, key, stream = _require(env, "ZULIP_SITE", "ZULIP_EMAIL", "ZULIP_API_KEY", "ZULIP_STREAM")
        form = urllib.parse.urlencode(
            {"type": "stream", "to": stream, "topic": event.dedupe_key, "content": text}
        ).encode()
        import base64

        auth = base64.b64encode(f"{email}:{key}".encode()).decode()
        return Request(
            "POST",
            f"{site.rstrip('/')}/api/v1/messages",
            {"Content-Type": "application/x-www-form-urlencoded", "Authorization": f"Basic {auth}"},
            form,
        )
    if name == "pushover":
        token, user = _require(env, "PUSHOVER_TOKEN", "PUSHOVER_USER")
        priority = "2" if event.severity == "critical" else "0"
        form = urllib.parse.urlencode(
            {"token": token, "user": user, "title": event.summary, "message": text, "priority": priority}
        ).encode()
        return Request(
            "POST",
            "https://api.pushover.net/1/messages.json",
            {"Content-Type": "application/x-www-form-urlencoded"},
            form,
        )
    if name == "gotify":
        url, token = _require(env, "GOTIFY_URL", "GOTIFY_TOKEN")
        return _json(
            "POST",
            f"{url.rstrip('/')}/message?token={urllib.parse.quote(token)}",
            {},
            {"title": event.summary, "message": text, "priority": 8 if event.severity == "critical" else 4},
        )
    if name == "pagerduty":
        (routing,) = _require(env, "PAGERDUTY_ROUTING_KEY")
        return _json(
            "POST",
            "https://events.pagerduty.com/v2/enqueue",
            {},
            {
                "routing_key": routing,
                "event_action": "trigger",
                "dedup_key": event.dedupe_key,
                "payload": {
                    "summary": event.summary[:1024],
                    "source": "openminds-provider-health",
                    "severity": "critical" if event.severity == "critical" else "warning",
                    "custom_details": event.payload(),
                },
            },
        )
    if name == "opsgenie":
        (key,) = _require(env, "OPSGENIE_API_KEY")
        return _json(
            "POST",
            "https://api.opsgenie.com/v2/alerts",
            {"Authorization": f"GenieKey {key}"},
            {
                "message": event.summary[:130],
                "alias": event.dedupe_key,
                "description": event.error_message[:15000],
                "priority": "P1" if event.severity == "critical" else "P3",
                "details": event.payload(),
            },
        )
    if name == "sms":
        sid, token, sender, recipient = _require(
            env, "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM", "TWILIO_TO"
        )
        import base64

        auth = base64.b64encode(f"{sid}:{token}".encode()).decode()
        form = urllib.parse.urlencode({"To": recipient, "From": sender, "Body": text}).encode()
        return Request(
            "POST",
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            {
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": f"Basic {auth}",
            },
            form,
        )
    if name == "signal":
        url, sender, recipient = _require(env, "SIGNAL_CLI_URL", "SIGNAL_FROM", "SIGNAL_TO")
        return _json(
            "POST",
            f"{url.rstrip('/')}/v2/send",
            {},
            {"number": sender, "recipients": [recipient], "message": text},
        )
    if name == "whatsapp":
        token, phone, recipient = _require(
            env, "WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "WHATSAPP_TO"
        )
        return _json(
            "POST",
            f"https://graph.facebook.com/v23.0/{phone}/messages",
            {"Authorization": f"Bearer {token}"},
            {
                "messaging_product": "whatsapp",
                "to": recipient,
                "type": "text",
                "text": {"body": text},
            },
        )
    if name == "x":
        (token,) = _require(env, "X_BEARER_TOKEN")
        return _json(
            "POST",
            "https://api.x.com/2/tweets",
            {"Authorization": f"Bearer {token}"},
            {"text": text[:280]},
        )
    if name == "mastodon":
        base, token = _require(env, "MASTODON_BASE_URL", "MASTODON_TOKEN")
        form = urllib.parse.urlencode({"status": text}).encode()
        return Request(
            "POST",
            f"{base.rstrip('/')}/api/v1/statuses",
            {"Content-Type": "application/x-www-form-urlencoded", "Authorization": f"Bearer {token}"},
            form,
        )
    if name == "facebook":
        token, page = _require(env, "META_PAGE_TOKEN", "META_PAGE_ID")
        form = urllib.parse.urlencode({"message": text, "access_token": token}).encode()
        return Request(
            "POST",
            f"https://graph.facebook.com/v23.0/{page}/feed",
            {"Content-Type": "application/x-www-form-urlencoded"},
            form,
        )
    if name == "messenger":
        token, recipient = _require(env, "META_PAGE_TOKEN", "MESSENGER_RECIPIENT")
        form = urllib.parse.urlencode(
            {
                "recipient": json.dumps({"id": recipient}),
                "messaging_type": "RESPONSE",
                "message": json.dumps({"text": text}),
                "access_token": token,
            }
        ).encode()
        return Request(
            "POST",
            "https://graph.facebook.com/v23.0/me/messages",
            {"Content-Type": "application/x-www-form-urlencoded"},
            form,
        )
    if name == "jira":
        base, email, token, project = _require(
            env, "JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_TOKEN", "JIRA_PROJECT"
        )
        import base64

        auth = base64.b64encode(f"{email}:{token}".encode()).decode()
        description = render_full(event)[:30000]
        return _json(
            "POST",
            f"{base.rstrip('/')}/rest/api/3/issue",
            {"Authorization": f"Basic {auth}"},
            {
                "fields": {
                    "project": {"key": project},
                    "summary": event.summary[:255],
                    "issuetype": {"name": "Task"},
                    "description": {
                        "type": "doc",
                        "version": 1,
                        "content": [
                            {"type": "paragraph", "content": [{"type": "text", "text": description}]}
                        ],
                    },
                }
            },
        )
    if name == "linear":
        key, team = _require(env, "LINEAR_API_KEY", "LINEAR_TEAM_ID")
        query = (
            "mutation IssueCreate($teamId: String!, $title: String!, $description: String!) {"
            " issueCreate(input: {teamId: $teamId, title: $title, description: $description})"
            " { success issue { id url } } }"
        )
        return _json(
            "POST",
            "https://api.linear.app/graphql",
            {"Authorization": key},
            {
                "query": query,
                "variables": {
                    "teamId": team,
                    "title": event.summary[:255],
                    "description": render_full(event)[:30000],
                },
            },
        )
    if name == "notion":
        token, database = _require(env, "NOTION_TOKEN", "NOTION_DATABASE_ID")
        title_property = env.get("NOTION_TITLE_PROPERTY", "Name")
        chunks = [text[index : index + 1800] for index in range(0, len(text), 1800)][:50]
        return _json(
            "POST",
            "https://api.notion.com/v1/pages",
            {"Authorization": f"Bearer {token}", "Notion-Version": "2022-06-28"},
            {
                "parent": {"database_id": database},
                "properties": {
                    title_property: {
                        "title": [{"type": "text", "text": {"content": event.summary[:2000]}}]
                    }
                },
                "children": [
                    {
                        "object": "block",
                        "type": "paragraph",
                        "paragraph": {
                            "rich_text": [{"type": "text", "text": {"content": chunk}}]
                        },
                    }
                    for chunk in chunks
                ],
            },
        )
    if name == "google-sheets":
        token, sheet = _require(env, "GOOGLE_ACCESS_TOKEN", "GOOGLE_SHEET_ID")
        cell_range = env.get("GOOGLE_SHEET_RANGE", "Sheet1!A1")
        encoded_range = urllib.parse.quote(cell_range, safe="")
        return _json(
            "POST",
            f"https://sheets.googleapis.com/v4/spreadsheets/{sheet}/values/{encoded_range}:append?valueInputOption=USER_ENTERED",
            {"Authorization": f"Bearer {token}"},
            {
                "values": [
                    [
                        event.created_at_ist,
                        event.severity,
                        event.domain,
                        event.summary,
                        event.dedupe_key,
                        event.model or "",
                        str(event.http_status or ""),
                        event.artifact_url or event.workflow_url or event.docs_url or "",
                    ]
                ]
            },
        )
    return None


@dataclass
class RequestSender:
    """Send a built request and return a redacted delivery result."""

    channel: Channel
    env: Mapping[str, str] = field(repr=False)
    timeout: float = 30.0
    opener: Callable[..., Any] = urllib.request.urlopen

    def send(self, event: NotificationEvent) -> Any:
        from .notifications import Delivery

        request = build_request(self.channel, event, self.env)
        if request is None:
            raise RuntimeError(f"{self.channel.name}: no request adapter")
        http_request = urllib.request.Request(
            request.url,
            data=request.body,
            headers=request.headers,
            method=request.method,
        )
        try:
            with self.opener(http_request, timeout=self.timeout) as response:
                return Delivery(self.channel.name, "sent", f"HTTP {response.status}")
        except urllib.error.HTTPError as error:
            return Delivery(self.channel.name, "failed", f"HTTP {error.code}")
        except Exception as error:
            return Delivery(self.channel.name, "failed", redact_string(str(error)))


def sender_for(channel: Channel, env: Mapping[str, str]) -> RequestSender | SequenceSender | None:
    """Build a sender when the channel has a complete placeholder credential set."""
    if any(not env.get(name) for name in channel.credential_env):
        return None
    test_event = NotificationEvent("test", "info", "test", "test")
    if build_sequence(channel, test_event, env) is not None:
        return SequenceSender(channel, env)
    if build_request(channel, test_event, env) is None:
        return None
    return RequestSender(channel, env)


@dataclass(frozen=True)
class SequenceStep:
    """One request in a dependent multi-step API flow."""

    method: str
    url: str
    headers: dict[str, str] = field(repr=False)
    body: str = field(repr=False)

    def render(self, context: Mapping[str, str]) -> Request:
        body = self.body
        headers = dict(self.headers)
        for key, value in context.items():
            body = body.replace(key, value)
            headers = {name: item.replace(key, value) for name, item in headers.items()}
        return Request(self.method, self.url, headers, body.encode())


def _context_key(field: str) -> str:
    return "__PREVIOUS_" + re.sub(r"(?<!^)(?=[A-Z])", "_", field).upper() + "__"


def build_sequence(
    channel: Channel, event: NotificationEvent, env: Mapping[str, str]
) -> list[SequenceStep] | None:
    """Return dependent API steps for channels that need more than one request."""
    if channel.name == "threads":
        token, user = _require(env, "THREADS_TOKEN", "THREADS_USER_ID")
        text = render_event(event, channel)
        return [
            SequenceStep(
                "POST",
                f"https://graph.threads.net/v1.0/{user}/threads",
                {"Content-Type": "application/x-www-form-urlencoded"},
                urllib.parse.urlencode(
                    {"media_type": "TEXT", "text": text, "access_token": token}
                ),
            ),
            SequenceStep(
                "POST",
                f"https://graph.threads.net/v1.0/{user}/threads_publish",
                {"Content-Type": "application/x-www-form-urlencoded"},
                urllib.parse.urlencode(
                    {"creation_id": "__PREVIOUS_ID__", "access_token": token}
                ),
            ),
        ]
    if channel.name == "instagram":
        token, user = _require(env, "META_PAGE_TOKEN", "INSTAGRAM_ACCOUNT_ID")
        image = env.get("INSTAGRAM_IMAGE_URL")
        if not image:
            return None
        caption = render_event(event, channel)
        return [
            SequenceStep(
                "POST",
                f"https://graph.facebook.com/v23.0/{user}/media",
                {"Content-Type": "application/x-www-form-urlencoded"},
                urllib.parse.urlencode(
                    {"image_url": image, "caption": caption, "access_token": token}
                ),
            ),
            SequenceStep(
                "POST",
                f"https://graph.facebook.com/v23.0/{user}/media_publish",
                {"Content-Type": "application/x-www-form-urlencoded"},
                urllib.parse.urlencode(
                    {"creation_id": "__PREVIOUS_ID__", "access_token": token}
                ),
            ),
        ]
    if channel.name == "bluesky":
        handle, password = _require(env, "BLUESKY_HANDLE", "BLUESKY_APP_PASSWORD")
        text = render_event(event, channel)[:300]
        created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        return [
            SequenceStep(
                "POST",
                "https://bsky.social/xrpc/com.atproto.server.createSession",
                {"Content-Type": "application/json"},
                json.dumps({"identifier": handle, "password": password}),
            ),
            SequenceStep(
                "POST",
                "https://bsky.social/xrpc/com.atproto.repo.createRecord",
                {
                    "Content-Type": "application/json",
                    "Authorization": "Bearer __PREVIOUS_ACCESS_JWT__",
                },
                json.dumps(
                    {
                        "repo": "__PREVIOUS_DID__",
                        "collection": "app.bsky.feed.post",
                        "record": {
                            "$type": "app.bsky.feed.post",
                            "text": text,
                            "createdAt": created_at,
                        },
                    }
                ),
            ),
        ]
    return None


@dataclass
class SequenceSender:
    """Execute a dependent request sequence and keep IDs out of repr."""

    channel: Channel
    env: Mapping[str, str] = field(repr=False)
    timeout: float = 30.0
    opener: Callable[..., Any] = urllib.request.urlopen

    def send(self, event: NotificationEvent) -> Any:
        from .notifications import Delivery

        steps = build_sequence(self.channel, event, self.env)
        if steps is None:
            raise RuntimeError(f"{self.channel.name}: no sequence adapter")
        context: dict[str, str] = {}
        for position, step in enumerate(steps):
            if position:
                required = set(
                    re.findall(
                        r"__PREVIOUS_[A-Z_]+__",
                        step.body + " ".join(step.headers.values()),
                    )
                )
                missing = sorted(required - set(context))
                if missing:
                    return Delivery(self.channel.name, "failed", f"missing response fields: {missing}")
            request = step.render(context)
            http_request = urllib.request.Request(
                request.url, data=request.body, headers=request.headers, method=request.method
            )
            try:
                with self.opener(http_request, timeout=self.timeout) as response:
                    payload = json.loads(response.read() or b"{}")
            except urllib.error.HTTPError as error:
                return Delivery(self.channel.name, "failed", f"HTTP {error.code}")
            except Exception as error:
                return Delivery(self.channel.name, "failed", redact_string(str(error)))
            context.update(
                {
                    _context_key(key): str(value)
                    for key, value in payload.items()
                    if isinstance(value, (str, int, float))
                }
            )
        return Delivery(self.channel.name, "sent", f"steps={len(steps)}")
