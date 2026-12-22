"""Balance/session state machine with no fallback path."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

from .api import HttpResponse, JsonApi


class BalanceError(RuntimeError):
    """Balance refresh or read failed; manual recovery is required."""


@dataclass(frozen=True)
class SessionState:
    """Rotatable dashboard session state."""

    refresh_token: str
    access_token: str | None = None
    expires_at: datetime | None = None


@dataclass(frozen=True)
class BalanceSnapshot:
    """Sanitized balance fields."""

    balance: float
    frozen_balance: float
    status: str
    role: str
    observed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def below(self, threshold: float) -> bool:
        return self.balance < threshold

    def as_dict(self) -> dict[str, Any]:
        return {
            "balance": self.balance,
            "frozen_balance": self.frozen_balance,
            "status": self.status,
            "role": self.role,
            "observed_at": self.observed_at.isoformat(),
        }


class SessionStore(Protocol):
    """Persist the rotated dashboard session."""

    def read(self) -> SessionState | None:
        """Return the current session state."""

    def write(self, state: SessionState) -> None:
        """Persist the rotated session state."""


def _error(response: HttpResponse) -> str:
    diagnostic = response.diagnostic()
    return f"HTTP {diagnostic['status']}: {diagnostic['body']}"


def refresh_session(api: JsonApi, refresh_token: str) -> SessionState:
    """Exchange a refresh token for a new access token; no fallback."""
    response = api.post(
        "/api/v1/auth/refresh",
        payload={"refresh_token": refresh_token},
    )
    if response.status != 200:
        raise BalanceError(f"refresh failed; manual recovery required: {_error(response)}")
    payload = response.json()
    data = payload.get("data", payload) if isinstance(payload, dict) else {}
    access = data.get("access_token") if isinstance(data, dict) else None
    rotated = data.get("refresh_token", refresh_token) if isinstance(data, dict) else refresh_token
    if not isinstance(access, str) or not access:
        raise BalanceError("refresh response did not contain an access token")
    expires = data.get("expires_in") if isinstance(data, dict) else None
    expires_at = None
    if isinstance(expires, (int, float)):
        expires_at = datetime.fromtimestamp(
            datetime.now(timezone.utc).timestamp() + expires, timezone.utc
        )
    return SessionState(refresh_token=str(rotated), access_token=access, expires_at=expires_at)


def fetch_balance(api: JsonApi, access_token: str) -> BalanceSnapshot:
    """Read balance fields from the dashboard session API."""
    response = api.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if response.status != 200:
        raise BalanceError(f"balance read failed: {_error(response)}")
    payload = response.json()
    data = payload.get("data", payload) if isinstance(payload, dict) else {}
    if not isinstance(data, dict):
        raise BalanceError("balance response shape is invalid")
    try:
        balance = float(data["balance"])
        frozen = float(data.get("frozen_balance", 0))
    except (KeyError, TypeError, ValueError) as error:
        raise BalanceError("balance response fields are invalid") from error
    return BalanceSnapshot(
        balance=balance,
        frozen_balance=frozen,
        status=str(data.get("status", "unknown")),
        role=str(data.get("role", "unknown")),
    )


def read_balance(api: JsonApi, store: SessionStore) -> BalanceSnapshot:
    """Refresh, persist the rotation, and read balance; fail on any step."""
    session = store.read()
    if session is None or not session.refresh_token:
        raise BalanceError("no refresh token available; manual recovery required")
    refreshed = refresh_session(api, session.refresh_token)
    snapshot = fetch_balance(api, refreshed.access_token or "")
    if refreshed.refresh_token != session.refresh_token:
        store.write(refreshed)
    return snapshot
