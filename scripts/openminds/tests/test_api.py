"""Tests for timeout-bounded HTTP primitives."""

from __future__ import annotations

import unittest
from dataclasses import dataclass, field

from scripts.openminds.api import HttpResponse, JsonApi, redact_url


@dataclass
class FakeTransport:
    response: HttpResponse
    calls: list[dict[str, object]] = field(default_factory=list)

    def request(self, method, url, headers, body, timeout):
        self.calls.append(
            {"method": method, "url": url, "headers": dict(headers), "body": body, "timeout": timeout}
        )
        return self.response


class ApiTests(unittest.TestCase):
    def test_json_request_carries_timeout_and_redacted_diagnostic(self) -> None:
        transport = FakeTransport(
            HttpResponse(200, {"Authorization": "secret"}, b'{"ok":true}', "https://example.test/x")
        )
        api = JsonApi("https://example.test/v1", transport=transport, timeout=7)
        response = api.get("/models", headers={"Authorization": "Bearer sk-secret12345"})
        self.assertEqual(response.json(), {"ok": True})
        self.assertEqual(transport.calls[0]["timeout"], 7)
        self.assertEqual(response.diagnostic()["headers"]["Authorization"], "<redacted>")
        self.assertNotIn("sk-secret", str(response.diagnostic()))

    def test_url_redacts_userinfo_and_query(self) -> None:
        self.assertEqual(
            redact_url("https://user:pass@example.test/v1/models?key=secret"),
            "https://example.test/v1/models",
        )


if __name__ == "__main__":
    unittest.main()
