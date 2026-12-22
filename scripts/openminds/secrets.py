"""External secret access with no fallback path."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from .balance import SessionState


class SecretError(RuntimeError):
    """A required secret is missing or malformed."""


class SecretProvider(Protocol):
    """Read secrets injected by the external manager."""

    def read(self, name: str) -> str:
        """Return a required secret or raise SecretError."""


class SecretWriter(Protocol):
    """Persist a rotated secret back to the external manager."""

    def write(self, name: str, value: str) -> None:
        """Write one secret."""


@dataclass(frozen=True)
class EnvironmentSecretProvider:
    """Read externally injected secrets from the process environment."""

    environ: dict[str, str]

    def read(self, name: str) -> str:
        normalized = name.upper().replace("/", "_").replace("-", "_")
        value = self.environ.get(name) or self.environ.get(normalized)
        if not value:
            raise SecretError(f"required secret is unavailable: {name}")
        return value


@dataclass
class MemorySecretStore:
    """Test double implementing both secret interfaces."""

    values: dict[str, str]

    def read(self, name: str) -> str:
        if name not in self.values:
            raise SecretError(f"required secret is unavailable: {name}")
        return self.values[name]

    def write(self, name: str, value: str) -> None:
        self.values[name] = value


def session_to_json(state: SessionState) -> str:
    """Serialize session state without exposing it in errors."""
    payload: dict[str, Any] = {"refresh_token": state.refresh_token}
    if state.access_token:
        payload["access_token"] = state.access_token
    if state.expires_at:
        payload["expires_at"] = state.expires_at.isoformat()
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def session_from_json(raw: str) -> SessionState:
    """Parse session state and reject malformed values."""
    try:
        payload = json.loads(raw)
        refresh = payload["refresh_token"]
        expires = payload.get("expires_at")
    except (json.JSONDecodeError, KeyError, TypeError) as error:
        raise SecretError("provider session secret is malformed") from error
    if not isinstance(refresh, str) or not refresh:
        raise SecretError("provider session secret has no refresh token")
    return SessionState(
        refresh_token=refresh,
        access_token=payload.get("access_token"),
        expires_at=datetime.fromisoformat(expires) if expires else None,
    )


class SessionSecretStore:
    """Balance SessionStore backed by one external JSON secret."""

    def __init__(
        self,
        provider: SecretProvider,
        writer: SecretWriter | None = None,
        name: str = "openminds/provider-session",
    ) -> None:
        self.provider = provider
        self.writer = writer
        self.name = name

    def read(self) -> SessionState | None:
        try:
            return session_from_json(self.provider.read(self.name))
        except SecretError:
            return None

    def write(self, state: SessionState) -> None:
        if self.writer is None:
            raise SecretError("secret writer is unavailable; rotation cannot be persisted")
        self.writer.write(self.name, session_to_json(state))
