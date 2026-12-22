"""Tests for external session secret storage."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from scripts.openminds.balance import SessionState
from scripts.openminds.secrets import (
    EnvironmentSecretProvider,
    MemorySecretStore,
    SecretError,
    SessionSecretStore,
    session_from_json,
    session_to_json,
)


class SecretTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        state = SessionState("r", "a", datetime(2026, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(session_from_json(session_to_json(state)), state)

    def test_missing_environment_secret_is_error(self) -> None:
        with self.assertRaises(SecretError):
            EnvironmentSecretProvider({}).read("openminds/provider-session")

    def test_session_store_reads_and_writes(self) -> None:
        memory = MemorySecretStore({})
        store = SessionSecretStore(memory, memory)
        self.assertIsNone(store.read())
        store.write(SessionState("r2"))
        self.assertEqual(store.read().refresh_token, "r2")

    def test_write_requires_writer(self) -> None:
        store = SessionSecretStore(MemorySecretStore({}))
        with self.assertRaisesRegex(SecretError, "writer is unavailable"):
            store.write(SessionState("r"))

    def test_malformed_secret_is_none_on_read_but_parse_errors(self) -> None:
        memory = MemorySecretStore({"openminds/provider-session": "{bad"})
        self.assertIsNone(SessionSecretStore(memory).read())
        with self.assertRaises(SecretError):
            session_from_json("{bad")


if __name__ == "__main__":
    unittest.main()
