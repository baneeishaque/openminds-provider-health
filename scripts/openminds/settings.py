"""Environment-backed settings with explicit placeholder validation."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Mapping

DEFAULT_BASE_URL = "https://openminds.one/v1"
DEFAULT_WARN_BALANCE = 50.0
DEFAULT_CRITICAL_BALANCE = 20.0
ALL_CHANNELS = (
    "email",
    "github-issue",
    "slack",
    "discord",
    "telegram",
    "matrix",
    "teams",
    "google-chat",
    "mattermost",
    "rocket-chat",
    "zulip",
    "ntfy",
    "pushover",
    "gotify",
    "pagerduty",
    "opsgenie",
    "sms",
    "whatsapp",
    "signal",
    "feishu",
    "dingtalk",
    "wecom",
    "x",
    "bluesky",
    "mastodon",
    "facebook",
    "instagram",
    "threads",
    "messenger",
    "rss",
    "google-sheets",
    "jira",
    "linear",
    "notion",
    "home-assistant",
    "webhook",
)


class SettingsError(ValueError):
    """Invalid or missing runtime setting."""


def _float(env: Mapping[str, str], name: str, default: float) -> float:
    raw = env.get(name)
    if raw in (None, ""):
        return default
    try:
        return float(raw)
    except ValueError as error:
        raise SettingsError(f"{name} must be numeric") from error


@dataclass(frozen=True)
class Settings:
    """Runtime settings; secret values are optional placeholders."""

    base_url: str = DEFAULT_BASE_URL
    api_key: str | None = None
    refresh_token: str | None = None
    secret_backend: str = "infisical"
    warn_balance: float = DEFAULT_WARN_BALANCE
    critical_balance: float = DEFAULT_CRITICAL_BALANCE
    channels: tuple[str, ...] = field(default_factory=tuple)
    dry_run: bool = True
    max_model_calls: int = 6

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        values = os.environ if env is None else env
        channels = tuple(
            channel
            for channel in values.get("OPENMINDS_NOTIFY_CHANNELS", "").split(",")
            if channel
        )
        unknown = sorted(set(channels) - set(ALL_CHANNELS))
        if unknown:
            raise SettingsError(f"unknown notification channels: {', '.join(unknown)}")
        warn = _float(values, "OPENMINDS_WARN_BALANCE", DEFAULT_WARN_BALANCE)
        critical = _float(values, "OPENMINDS_CRITICAL_BALANCE", DEFAULT_CRITICAL_BALANCE)
        if critical >= warn:
            raise SettingsError("critical balance must be below warning balance")
        return cls(
            base_url=values.get("OPENMINDS_BASE_URL", DEFAULT_BASE_URL),
            api_key=values.get("OPENMINDS_API_KEY") or None,
            refresh_token=values.get("OPENMINDS_REFRESH_TOKEN") or None,
            secret_backend=values.get("OPENMINDS_SECRET_BACKEND", "infisical"),
            warn_balance=warn,
            critical_balance=critical,
            channels=channels,
            dry_run=values.get("OPENMINDS_DRY_RUN", "1") not in ("0", "false", "False"),
            max_model_calls=int(values.get("OPENMINDS_MAX_MODEL_CALLS", "6")),
        )
