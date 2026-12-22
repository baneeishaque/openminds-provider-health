"""Tests for JSONC reading and provider replacement."""

from __future__ import annotations

import unittest

from scripts.openminds.jsonc_edit import JsoncError, loads, replace_provider, strip_jsonc

FIXTURE = """{
  // provider comment
  "provider": {
    "other": {
      "a": 1,
    }, // trailing member comment
    "openminds": {
      "id": "openminds",
      "models": {},
      "blacklist": [],
    },
  },
  "list": [1, 2,],
}
"""


class JsoncTests(unittest.TestCase):
    def test_loads_comments_and_trailing_commas(self) -> None:
        value = loads(FIXTURE)
        self.assertEqual(value["provider"]["other"], {"a": 1})
        self.assertEqual(value["list"], [1, 2])
        self.assertNotIn("//", strip_jsonc(FIXTURE))

    def test_replace_existing_provider_only(self) -> None:
        provider = {"id": "openminds", "models": {"m": {"name": "M"}}, "blacklist": ["m"]}
        change = replace_provider(FIXTURE, "openminds", provider)
        self.assertTrue(change.changed)
        payload = loads(change.after)
        self.assertEqual(payload["provider"]["openminds"], provider)
        self.assertEqual(payload["provider"]["other"], {"a": 1})
        self.assertIn("// provider comment", change.after)
        self.assertIn("// trailing member comment", change.after)
        self.assertIn('\n      "id": "openminds"', change.after)

    def test_missing_provider_is_rejected(self) -> None:
        with self.assertRaisesRegex(JsoncError, "key not found"):
            replace_provider(FIXTURE, "missing", {"id": "missing"})

    def test_unbalanced_object_is_rejected(self) -> None:
        with self.assertRaises(JsoncError):
            loads('{"provider": {"openminds": {}}')


if __name__ == "__main__":
    unittest.main()
