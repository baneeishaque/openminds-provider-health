"""Static adapter capability inventory for every registered channel."""

from __future__ import annotations

from .notifications import CHANNEL_MAP
from .settings import ALL_CHANNELS

_REQUEST_CHANNELS = {
    "telegram",
    "matrix",
    "zulip",
    "pushover",
    "gotify",
    "pagerduty",
    "opsgenie",
    "sms",
    "signal",
    "whatsapp",
    "x",
    "mastodon",
    "facebook",
    "messenger",
    "google-sheets",
    "jira",
    "linear",
    "notion",
}
_SEQUENCE_CHANNELS = {"instagram", "threads", "bluesky"}


def adapter_kind(channel: str) -> str:
    """Return the adapter family used for one channel."""
    if channel == "email":
        return "smtp"
    if channel == "github-issue":
        return "github-issue"
    if channel == "rss":
        return "rss"
    if channel in _SEQUENCE_CHANNELS:
        return "sequence"
    if channel in _REQUEST_CHANNELS:
        return "request"
    if CHANNEL_MAP[channel].transport == "webhook":
        return "webhook"
    return "unsupported"


def capability_matrix() -> dict[str, str]:
    """Return the adapter family for every registered channel."""
    return {channel: adapter_kind(channel) for channel in ALL_CHANNELS}


def unsupported_channels() -> list[str]:
    """Return channels lacking an adapter family."""
    return [channel for channel, kind in capability_matrix().items() if kind == "unsupported"]
