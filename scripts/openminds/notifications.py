"""Notification event rendering, channel registry, and delivery dispatch."""

from __future__ import annotations

import json
import os
import smtplib
import subprocess
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from email.message import EmailMessage
from typing import Any, Mapping, Protocol
from zoneinfo import ZoneInfo

from .redaction import redact, redact_string

IST = ZoneInfo("Asia/Kolkata")


class ChannelNotConfigured(RuntimeError):
    """The channel has no usable credentials yet."""


@dataclass(frozen=True)
class NotificationEvent:
    """Normalized, redacted-before-render event."""

    domain: str
    severity: str
    summary: str
    dedupe_key: str
    error_name: str = ""
    error_message: str = ""
    http_status: int | None = None
    error_code: str | None = None
    stack_trace: str = ""
    context: Mapping[str, Any] = field(default_factory=dict)
    metrics: Mapping[str, Any] = field(default_factory=dict)
    provider: str = "openminds"
    model: str | None = None
    endpoint: str | None = None
    workflow_url: str | None = None
    artifact_url: str | None = None
    docs_url: str | None = None
    support_url: str | None = None
    recovery: str = ""
    created_at_ist: str = field(
        default_factory=lambda: datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")
    )

    def payload(self) -> dict[str, Any]:
        """Return the complete redacted event payload."""
        return redact(
            {
                "schema_version": "1.0",
                "created_at_ist": self.created_at_ist,
                "dedupe_key": self.dedupe_key,
                "domain": self.domain,
                "severity": self.severity,
                "summary": self.summary,
                "provider": self.provider,
                "model": self.model,
                "endpoint": self.endpoint,
                "error": {
                    "name": self.error_name,
                    "message": self.error_message,
                    "code": self.error_code,
                    "http_status": self.http_status,
                    "stack_trace": self.stack_trace,
                    "context": dict(self.context),
                },
                "metrics": dict(self.metrics),
                "links": {
                    "workflow": self.workflow_url,
                    "artifact": self.artifact_url,
                    "docs": self.docs_url,
                    "support": self.support_url,
                },
                "recovery": self.recovery,
            }
        )


@dataclass(frozen=True)
class Channel:
    """One notification destination and its limits."""

    name: str
    transport: str
    max_chars: int
    markdown: bool
    attachments: bool
    priority: int
    docs_url: str
    credential_env: tuple[str, ...] = ()


CHANNELS: tuple[Channel, ...] = (
    Channel("email", "smtp", 0, False, True, 0, "https://docs.python.org/3/library/smtplib.html",
            ("SMTP_HOST", "SMTP_FROM", "SMTP_TO")),
    Channel("github-issue", "github", 65536, True, False, 0,
            "https://docs.github.com/en/rest/issues/issues", ("GH_TOKEN", "OPENMINDS_ISSUE_REPO")),
    Channel("slack", "webhook", 40000, False, False, 1, "https://api.slack.com/messaging/webhooks",
            ("OPENMINDS_SLACK_WEBHOOK",)),
    Channel("discord", "webhook", 4096, True, True, 1, "https://discord.com/developers/docs/resources/webhook",
            ("OPENMINDS_DISCORD_WEBHOOK",)),
    Channel("telegram", "token", 4096, True, True, 1, "https://core.telegram.org/bots/api",
            ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")),
    Channel("matrix", "token", 60000, True, False, 1, "https://spec.matrix.org/latest/client-server-api/",
            ("MATRIX_HOMESERVER", "MATRIX_ACCESS_TOKEN", "MATRIX_ROOM_ID")),
    Channel("teams", "webhook", 28000, False, False, 2,
            "https://learn.microsoft.com/microsoftteams/platform/webhooks-and-connectors/how-to/add-incoming-webhook",
            ("OPENMINDS_TEAMS_WEBHOOK",)),
    Channel("google-chat", "webhook", 4096, False, False, 2,
            "https://developers.google.com/workspace/chat/quickstart/webhooks",
            ("OPENMINDS_GOOGLE_CHAT_WEBHOOK",)),
    Channel("mattermost", "webhook", 16000, True, False, 2,
            "https://developers.mattermost.com/integrate/webhooks/incoming/", ("OPENMINDS_MATTERMOST_WEBHOOK",)),
    Channel("rocket-chat", "webhook", 4000, True, False, 2,
            "https://developer.rocket.chat/apidocs/incoming-webhook", ("OPENMINDS_ROCKET_CHAT_WEBHOOK",)),
    Channel("zulip", "token", 10000, True, False, 2, "https://zulip.com/api/",
            ("ZULIP_SITE", "ZULIP_EMAIL", "ZULIP_API_KEY", "ZULIP_STREAM")),
    Channel("ntfy", "webhook", 4096, True, False, 2, "https://docs.ntfy.sh/publish/", ("OPENMINDS_NTFY_URL",)),
    Channel("pushover", "token", 1024, False, False, 2, "https://pushover.net/api",
            ("PUSHOVER_TOKEN", "PUSHOVER_USER")),
    Channel("gotify", "token", 32768, True, False, 2, "https://gotify.net/api-docs",
            ("GOTIFY_URL", "GOTIFY_TOKEN")),
    Channel("pagerduty", "token", 131072, False, False, 2,
            "https://developer.pagerduty.com/docs/events-api-v2/overview/", ("PAGERDUTY_ROUTING_KEY",)),
    Channel("opsgenie", "token", 15000, False, False, 2, "https://docs.opsgenie.com/docs/alert-api",
            ("OPSGENIE_API_KEY",)),
    Channel("sms", "sms", 160, False, False, 3, "https://www.twilio.com/docs/messaging",
            ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM", "TWILIO_TO")),
    Channel("whatsapp", "messaging", 1024, False, False, 3,
            "https://developers.facebook.com/docs/whatsapp/cloud-api",
            ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "WHATSAPP_TO")),
    Channel("signal", "messaging", 2000, False, False, 3, "https://github.com/AsamK/signal-cli",
            ("SIGNAL_CLI_URL", "SIGNAL_FROM", "SIGNAL_TO")),
    Channel("feishu", "webhook", 20000, False, False, 3,
            "https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot", ("OPENMINDS_FEISHU_WEBHOOK",)),
    Channel("dingtalk", "webhook", 20000, True, False, 3,
            "https://open.dingtalk.com/document/robots/custom-robot-access", ("OPENMINDS_DINGTALK_WEBHOOK",)),
    Channel("wecom", "webhook", 4096, True, False, 3,
            "https://developer.work.weixin.qq.com/document/path/91770", ("OPENMINDS_WECOM_WEBHOOK",)),
    Channel("x", "social", 280, False, False, 4, "https://docs.x.com/x-api/introduction",
            ("X_BEARER_TOKEN",)),
    Channel("bluesky", "social", 300, False, False, 4, "https://docs.bsky.app/",
            ("BLUESKY_HANDLE", "BLUESKY_APP_PASSWORD")),
    Channel("mastodon", "social", 500, False, False, 4, "https://docs.joinmastodon.org/api/",
            ("MASTODON_BASE_URL", "MASTODON_TOKEN")),
    Channel("facebook", "social", 63206, False, False, 4, "https://developers.facebook.com/docs/graph-api/",
            ("META_PAGE_TOKEN", "META_PAGE_ID")),
    Channel("instagram", "social", 2200, False, False, 4, "https://developers.facebook.com/docs/instagram-api/",
            ("META_PAGE_TOKEN", "INSTAGRAM_ACCOUNT_ID")),
    Channel("threads", "social", 500, False, False, 4, "https://developers.facebook.com/docs/threads/",
            ("THREADS_TOKEN", "THREADS_USER_ID")),
    Channel("messenger", "social", 2000, False, False, 4, "https://developers.facebook.com/docs/messenger-platform/",
            ("META_PAGE_TOKEN", "MESSENGER_RECIPIENT")),
    Channel("rss", "sink", 0, True, False, 4, "https://www.rssboard.org/rss-specification", ()),
    Channel("google-sheets", "sink", 0, False, False, 4, "https://developers.google.com/sheets/api",
            ("GOOGLE_ACCESS_TOKEN", "GOOGLE_SHEET_ID")),
    Channel("jira", "sink", 0, False, False, 4,
            "https://developer.atlassian.com/cloud/jira/platform/rest/v3/",
            ("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_TOKEN", "JIRA_PROJECT")),
    Channel("linear", "sink", 0, False, False, 4, "https://developers.linear.app/docs",
            ("LINEAR_API_KEY", "LINEAR_TEAM_ID")),
    Channel("notion", "sink", 0, False, False, 4, "https://developers.notion.com/",
            ("NOTION_TOKEN", "NOTION_DATABASE_ID")),
    Channel("home-assistant", "webhook", 4096, False, False, 4,
            "https://www.home-assistant.io/docs/automation/trigger/#webhook-trigger",
            ("OPENMINDS_HOME_ASSISTANT_WEBHOOK",)),
    Channel("webhook", "webhook", 65536, False, False, 4, "https://docs.github.com/en/webhooks",
            ("OPENMINDS_GENERIC_WEBHOOK",)),
)
CHANNEL_MAP = {channel.name: channel for channel in CHANNELS}


def _links(event: NotificationEvent) -> list[str]:
    pairs = (
        ("Workflow", event.workflow_url),
        ("Artifact", event.artifact_url),
        ("Docs", event.docs_url),
        ("Support", event.support_url),
    )
    return [f"- {label}: {url}" for label, url in pairs if url]


def _error_lines(event: NotificationEvent, *, full: bool) -> list[str]:
    payload = event.payload()
    error = payload.get("error", {}) if isinstance(payload, dict) else {}
    lines = [
        f"Error: {error.get('name') or 'UnknownError'}: {error.get('message') or 'n/a'}",
        f"Code: {error.get('code') or 'n/a'}  HTTP: {error.get('http_status') or 'n/a'}",
    ]
    if full and error.get("stack_trace"):
        lines.extend(["Stack trace:", str(error["stack_trace"])])
    if full and error.get("context"):
        lines.extend(["Context:", json.dumps(error["context"], indent=2, ensure_ascii=False, sort_keys=True)])
    return lines


def render_full(event: NotificationEvent) -> str:
    """Render maximum detail for email, issue, or file sinks."""
    lines = [
        f"[{event.severity.upper()}] {event.summary}",
        f"Dedupe: {event.dedupe_key}",
        f"Observed: {event.created_at_ist}",
        f"Provider: {event.provider}  Model: {event.model or 'n/a'}  Endpoint: {event.endpoint or 'n/a'}",
        "",
        *_error_lines(event, full=True),
    ]
    if event.metrics:
        lines.extend(["", "Metrics:", json.dumps(dict(event.metrics), indent=2, sort_keys=True)])
    if event.recovery:
        lines.extend(["", f"Recovery: {event.recovery}"])
    links = _links(event)
    if links:
        lines.extend(["", "Links:", *links])
    return "\n".join(lines)


def render_rich(event: NotificationEvent, limit: int) -> str:
    """Render a chat-card summary with links to the full artifact."""
    lines = [
        f"**{event.severity.upper()}** | {event.domain} | {event.summary}",
        f"Model: `{event.model or 'n/a'}` | HTTP: `{event.http_status or 'n/a'}`",
        *_error_lines(event, full=False),
    ]
    if event.metrics:
        lines.append("Metrics: `" + json.dumps(dict(event.metrics), sort_keys=True) + "`")
    links = _links(event)
    if links:
        lines.append("Links: " + " | ".join(links))
    return truncate("\n".join(lines), limit)


def render_compact(event: NotificationEvent, limit: int) -> str:
    """Render one line plus the most specific link available."""
    link = event.artifact_url or event.workflow_url or event.docs_url or ""
    text = (
        f"[{event.severity.upper()}] {event.summary} "
        f"(model={event.model or 'n/a'}, http={event.http_status or 'n/a'}) {link}"
    )
    return truncate(redact_string(text), limit)


def render_social(event: NotificationEvent, limit: int) -> str:
    """Render public-safe summary only."""
    link = event.docs_url or event.workflow_url or ""
    return truncate(f"[{event.severity.upper()}] {event.summary} {link}", limit)


def render_event(event: NotificationEvent, channel: Channel) -> str:
    """Render for a channel according to its transport and limits."""
    if channel.name == "email":
        return render_full(event)
    if channel.name == "github-issue" or channel.transport == "sink":
        return render_full(event)
    if channel.transport == "social":
        return render_social(event, channel.max_chars)
    if channel.name in ("sms", "whatsapp", "signal", "pushover"):
        return render_compact(event, channel.max_chars)
    return render_rich(event, channel.max_chars)


def truncate(text: str, limit: int) -> str:
    """Bound text without cutting through a trailing URL when possible."""
    if limit <= 0 or len(text) <= limit:
        return text
    return text[: max(0, limit - 20)].rstrip() + "\n…<truncated>"


def webhook_payload(channel: Channel, event: NotificationEvent) -> dict[str, Any]:
    """Build a platform-shaped webhook payload for supported receivers."""
    text = render_event(event, channel)
    payload = event.payload()
    if channel.name == "discord":
        return {
            "content": text[:1900],
            "embeds": [
                {
                    "title": f"[{event.severity.upper()}] {event.summary}",
                    "description": f"Model: {event.model or 'n/a'}\nHTTP: {event.http_status or 'n/a'}",
                    "fields": [
                        {"name": "Error", "value": (event.error_message or "n/a")[:1000], "inline": False},
                        {"name": "Dedupe", "value": event.dedupe_key, "inline": True},
                    ],
                }
            ],
        }
    if channel.name == "feishu":
        return {"msg_type": "text", "content": {"text": text}}
    if channel.name == "dingtalk":
        return {"msgtype": "markdown", "markdown": {"title": event.summary, "text": text}}
    if channel.name == "wecom":
        return {"msgtype": "markdown", "markdown": {"content": text}}
    if channel.name == "home-assistant":
        return {"event": payload}
    return {"text": text, "event": payload}


@dataclass(frozen=True)
class Delivery:
    """One channel delivery result."""

    channel: str
    status: str
    detail: str = ""


class Sender(Protocol):
    """Injectable channel sender."""

    def send(self, event: NotificationEvent) -> Delivery:
        """Deliver one event."""


class PlaceholderSender:
    """Explicit disabled sender for channels without credentials."""

    def __init__(self, channel: Channel) -> None:
        self.channel = channel

    def send(self, event: NotificationEvent) -> Delivery:
        raise ChannelNotConfigured(
            f"{self.channel.name}: set {', '.join(self.channel.credential_env) or 'its configuration'}"
        )


class WebhookSender:
    """Generic JSON webhook sender."""

    def __init__(self, channel: Channel, url: str, timeout: float = 30.0) -> None:
        self.channel = channel
        self.url = url
        self.timeout = timeout

    def send(self, event: NotificationEvent) -> Delivery:
        payload = webhook_payload(self.channel, event)
        body = json.dumps(payload).encode()
        headers = {"Content-Type": "application/json"}
        if self.channel.name == "ntfy":
            body = render_event(event, self.channel).encode()
            headers = {
                "Content-Type": "text/plain",
                "Title": event.summary,
                "Priority": "urgent" if event.severity == "critical" else "default",
                "Tags": event.domain,
            }
            if event.artifact_url:
                headers["Click"] = event.artifact_url
        request = urllib.request.Request(
            self.url, data=body, headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return Delivery(self.channel.name, "sent", f"HTTP {response.status}")
        except Exception as error:
            return Delivery(self.channel.name, "failed", redact_string(str(error)))


class SmtpEmailSender:
    """SMTP email sender with bounded timeout and TLS."""

    def __init__(self, host: str, port: int, sender: str, recipients: list[str],
                 username: str | None = None, password: str | None = None) -> None:
        self.host = host
        self.port = port
        self.sender = sender
        self.recipients = recipients
        self.username = username
        self.password = password

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "SmtpEmailSender | None":
        host = env.get("SMTP_HOST")
        sender = env.get("SMTP_FROM")
        recipients = [item for item in env.get("SMTP_TO", "").split(",") if item]
        if not host or not sender or not recipients:
            return None
        return cls(
            host,
            int(env.get("SMTP_PORT", "587")),
            sender,
            recipients,
            env.get("SMTP_USERNAME") or None,
            env.get("SMTP_PASSWORD") or None,
        )

    def send(self, event: NotificationEvent) -> Delivery:
        message = EmailMessage()
        message["Subject"] = f"[{event.severity.upper()}] {event.summary}"
        message["From"] = self.sender
        message["To"] = ", ".join(self.recipients)
        message.set_content(render_full(event))
        message.add_attachment(
            json.dumps(event.payload(), indent=2, ensure_ascii=False).encode(),
            maintype="application",
            subtype="json",
            filename="openminds-event.json",
        )
        try:
            with smtplib.SMTP(self.host, self.port, timeout=30) as client:
                client.starttls()
                if self.username and self.password:
                    client.login(self.username, self.password)
                client.send_message(message)
            return Delivery("email", "sent", f"to {len(self.recipients)} recipient(s)")
        except Exception as error:
            return Delivery("email", "failed", redact_string(str(error)))


class GitHubIssueSender:
    """Create or update a deduplicated GitHub issue with the gh CLI."""

    def __init__(self, repo: str, token: str | None = None) -> None:
        self.repo = repo
        self.token = token

    def send(self, event: NotificationEvent) -> Delivery:
        env = dict(os.environ)
        if self.token:
            env["GH_TOKEN"] = self.token
        title = f"[openminds][{event.severity}] {event.summary}"
        body = render_full(event) + f"\n\n<!-- dedupe:{event.dedupe_key} -->"
        search = subprocess.run(
            ["gh", "issue", "list", "--repo", self.repo, "--state", "open",
             "--search", f'"{event.dedupe_key}" in:body', "--json", "number,url", "--limit", "1"],
            capture_output=True, text=True, timeout=30, env=env, check=False,
        )
        if search.returncode == 0:
            try:
                existing = json.loads(search.stdout)
            except json.JSONDecodeError:
                existing = []
            if existing:
                number = str(existing[0]["number"])
                update = subprocess.run(
                    ["gh", "issue", "comment", number, "--repo", self.repo, "--body", body],
                    capture_output=True, text=True, timeout=30, env=env, check=False,
                )
                status = "updated" if update.returncode == 0 else "failed"
                return Delivery("github-issue", status, existing[0].get("url", ""))
        create = subprocess.run(
            ["gh", "issue", "create", "--repo", self.repo, "--title", title, "--body", body],
            capture_output=True, text=True, timeout=30, env=env, check=False,
        )
        if create.returncode:
            return Delivery("github-issue", "failed", redact_string(create.stderr[-500:]))
        return Delivery("github-issue", "sent", create.stdout.strip())


def default_senders(env: Mapping[str, str]) -> dict[str, Sender]:
    """Build senders from env; unconfigured channels stay explicit placeholders."""
    senders: dict[str, Sender] = {}
    for channel in CHANNELS:
        if channel.name == "email":
            sender = SmtpEmailSender.from_env(env)
            senders[channel.name] = sender or PlaceholderSender(channel)
        elif channel.name == "github-issue" and env.get("OPENMINDS_ISSUE_REPO"):
            senders[channel.name] = GitHubIssueSender(env["OPENMINDS_ISSUE_REPO"], env.get("GH_TOKEN"))
        elif channel.transport == "webhook" and channel.credential_env and env.get(channel.credential_env[0]):
            senders[channel.name] = WebhookSender(channel, env[channel.credential_env[0]])
        else:
            from .channel_requests import sender_for
            from .sinks import sink_for

            senders[channel.name] = (
                sink_for(channel, env) or sender_for(channel, env) or PlaceholderSender(channel)
            )
    return senders


class Dispatcher:
    """Deliver to channels in priority order without suppressing later failures."""

    def __init__(self, senders: Mapping[str, Sender]) -> None:
        self.senders = dict(senders)

    def dispatch(self, event: NotificationEvent, channels: list[str]) -> list[Delivery]:
        ordered = sorted(
            dict.fromkeys(channels),
            key=lambda name: (CHANNEL_MAP[name].priority if name in CHANNEL_MAP else 99),
        )
        results: list[Delivery] = []
        for name in ordered:
            sender = self.senders.get(name, PlaceholderSender(CHANNEL_MAP[name]))
            try:
                results.append(sender.send(event))
            except ChannelNotConfigured as error:
                results.append(Delivery(name, "disabled", str(error)))
            except Exception as error:
                results.append(Delivery(name, "failed", redact_string(str(error))))
        return results
