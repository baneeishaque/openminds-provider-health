"""Tests for recursive secret redaction."""

from __future__ import annotations

import unittest

from scripts.openminds.redaction import REDACTED, redact, redact_headers, redact_string


class RedactionTests(unittest.TestCase):
    def test_secret_shapes_are_redacted(self) -> None:
        text = "key=sk-abcdefgh12345 jwt=eyJhbGciOiJIUzI1NiJ9.payload.signature"
        result = redact_string(text)
        self.assertNotIn("sk-abcdefgh12345", result)
        self.assertNotIn("eyJhbGci", result)
        self.assertEqual(result.count(REDACTED), 2)

    def test_sensitive_mapping_keys_are_redacted_recursively(self) -> None:
        result = redact({"outer": [{"api_key": "value", "safe": "visible"}]})
        self.assertEqual(result["outer"][0]["api_key"], REDACTED)
        self.assertEqual(result["outer"][0]["safe"], "visible")

    def test_headers_preserve_names_only(self) -> None:
        result = redact_headers({"Authorization": "Bearer abcdefgh", "Accept": "application/json"})
        self.assertEqual(result["Authorization"], REDACTED)
        self.assertEqual(result["Accept"], "application/json")

    def test_bytes_are_redacted(self) -> None:
        self.assertEqual(redact(b"secret"), REDACTED)


if __name__ == "__main__":
    unittest.main()
