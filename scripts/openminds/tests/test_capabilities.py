"""Tests for the static channel capability inventory."""

from __future__ import annotations

import unittest

from scripts.openminds.capabilities import adapter_kind, capability_matrix, unsupported_channels
from scripts.openminds.settings import ALL_CHANNELS


class CapabilityTests(unittest.TestCase):
    def test_every_channel_has_an_adapter(self) -> None:
        self.assertEqual(unsupported_channels(), [])
        self.assertEqual(set(capability_matrix()), set(ALL_CHANNELS))

    def test_representative_families(self) -> None:
        self.assertEqual(adapter_kind("email"), "smtp")
        self.assertEqual(adapter_kind("slack"), "webhook")
        self.assertEqual(adapter_kind("telegram"), "request")
        self.assertEqual(adapter_kind("threads"), "sequence")
        self.assertEqual(adapter_kind("rss"), "rss")


if __name__ == "__main__":
    unittest.main()
