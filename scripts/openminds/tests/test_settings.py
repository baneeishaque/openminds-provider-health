"""Tests for environment-backed settings."""

from __future__ import annotations

import unittest

from scripts.openminds.settings import Settings, SettingsError


class SettingsTests(unittest.TestCase):
    def test_defaults_are_dry_run_and_safe(self) -> None:
        settings = Settings.from_env({})
        self.assertTrue(settings.dry_run)
        self.assertEqual(settings.base_url, "https://openminds.one/v1")
        self.assertLess(settings.critical_balance, settings.warn_balance)

    def test_channels_are_validated(self) -> None:
        settings = Settings.from_env({"OPENMINDS_NOTIFY_CHANNELS": "email,slack,webhook"})
        self.assertEqual(settings.channels, ("email", "slack", "webhook"))
        with self.assertRaises(SettingsError):
            Settings.from_env({"OPENMINDS_NOTIFY_CHANNELS": "email,unknown"})

    def test_threshold_order_is_enforced(self) -> None:
        with self.assertRaises(SettingsError):
            Settings.from_env({"OPENMINDS_WARN_BALANCE": "10", "OPENMINDS_CRITICAL_BALANCE": "20"})


if __name__ == "__main__":
    unittest.main()
