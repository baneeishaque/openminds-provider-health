"""Tests for the balance/session state machine."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from scripts.openminds.api import HttpResponse, JsonApi
from scripts.openminds.balance import (
    BalanceError,
    SessionState,
    fetch_balance,
    read_balance,
    refresh_session,
)


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, headers, body, timeout):
        self.calls.append({"method": method, "url": url, "headers": dict(headers), "body": body})
        if not self.responses:
            raise AssertionError("unexpected request")
        return self.responses.pop(0)


class MemoryStore:
    def __init__(self, state):
        self.state = state
        self.writes = []

    def read(self):
        return self.state

    def write(self, state):
        self.state = state
        self.writes.append(state)


def response(status: int, body: bytes) -> HttpResponse:
    return HttpResponse(status, {}, body, "https://openminds.one/api/v1/test")


class BalanceTests(unittest.TestCase):
    def test_refresh_parses_rotation_and_expiry(self) -> None:
        transport = FakeTransport(
            [response(200, b'{"data":{"access_token":"a","refresh_token":"r2","expires_in":60}}')]
        )
        state = refresh_session(JsonApi("https://openminds.one", transport=transport), "r1")
        self.assertEqual(state.refresh_token, "r2")
        self.assertEqual(state.access_token, "a")
        self.assertIsNotNone(state.expires_at)
        self.assertNotIn("r1", str(transport.calls[0]["headers"]))

    def test_refresh_failure_has_no_fallback(self) -> None:
        transport = FakeTransport([response(401, b'{"error":"expired"}')])
        with self.assertRaisesRegex(BalanceError, "manual recovery"):
            refresh_session(JsonApi("https://openminds.one", transport=transport), "r1")
        self.assertEqual(len(transport.calls), 1)

    def test_read_balance_persists_rotated_session(self) -> None:
        transport = FakeTransport(
            [
                response(200, b'{"data":{"access_token":"a2","refresh_token":"r2","expires_in":60}}'),
                response(200, b'{"data":{"balance":42.5,"frozen_balance":1,"status":"active","role":"user"}}'),
            ]
        )
        store = MemoryStore(SessionState("r1"))
        snapshot = read_balance(JsonApi("https://openminds.one", transport=transport), store)
        self.assertEqual(snapshot.balance, 42.5)
        self.assertEqual(store.state.refresh_token, "r2")
        self.assertEqual(store.writes[-1].access_token, "a2")

    def test_balance_failure_does_not_persist_rotation(self) -> None:
        transport = FakeTransport(
            [
                response(200, b'{"data":{"access_token":"a2","refresh_token":"r2"}}'),
                response(401, b'{"error":"bad token"}'),
            ]
        )
        store = MemoryStore(SessionState("r1"))
        with self.assertRaises(BalanceError):
            read_balance(JsonApi("https://openminds.one", transport=transport), store)
        self.assertEqual(store.writes, [])

    def test_missing_refresh_token_is_error(self) -> None:
        store = MemoryStore(None)
        with self.assertRaisesRegex(BalanceError, "no refresh token"):
            read_balance(JsonApi("https://openminds.one", transport=FakeTransport([])), store)

    def test_fetch_balance_validation(self) -> None:
        transport = FakeTransport([response(200, b'{"data":{"balance":"3.5"}}')])
        snapshot = fetch_balance(JsonApi("https://openminds.one", transport=transport), "a")
        self.assertEqual(snapshot.balance, 3.5)
        self.assertEqual(snapshot.status, "unknown")


if __name__ == "__main__":
    unittest.main()
