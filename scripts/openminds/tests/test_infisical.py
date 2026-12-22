"""Tests for Infisical OIDC secret rotation."""

from __future__ import annotations

import json
import unittest

from scripts.openminds.api import HttpResponse
from scripts.openminds.balance import SessionState
from scripts.openminds.infisical import (
    GitHubOidcTokenProvider,
    InfisicalError,
    InfisicalOidcClient,
    InfisicalOidcSecretWriter,
)


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, headers, body, timeout):
        self.calls.append(
            {"method": method, "url": url, "headers": dict(headers), "body": body, "timeout": timeout}
        )
        if not self.responses:
            raise AssertionError("unexpected request")
        return self.responses.pop(0)


def response(status: int, payload: dict) -> HttpResponse:
    return HttpResponse(status, {}, json.dumps(payload).encode(), "https://example.test")


class InfisicalTests(unittest.TestCase):
    def build(self, responses):
        transport = FakeTransport(responses)
        token = GitHubOidcTokenProvider(
            {
                "ACTIONS_ID_TOKEN_REQUEST_URL": "https://oidc.test/token?x=1",
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "request-token",
            },
            "https://github.com/example",
            transport=transport,
        )
        client = InfisicalOidcClient(
            "https://infisical.test", "identity-1", organization_slug="org", transport=transport
        )
        writer = InfisicalOidcSecretWriter(token, client, project_id="project-1", environment="prod")
        return writer, transport

    def test_oidc_login_and_secret_update(self) -> None:
        writer, transport = self.build(
            [
                response(200, {"value": "github-jwt"}),
                response(200, {"accessToken": "infisical-access"}),
                response(200, {"secret": {"secretKey": "OPENMINDS_PROVIDER_SESSION"}}),
            ]
        )
        writer.write_session(SessionState("refresh-token", "access-token"))

        oidc, login, update = transport.calls
        self.assertIn("audience=https%3A%2F%2Fgithub.com%2Fexample", oidc["url"])
        self.assertEqual(oidc["headers"]["Authorization"], "Bearer request-token")
        self.assertEqual(json.loads(login["body"])["identityId"], "identity-1")
        self.assertEqual(json.loads(login["body"])["jwt"], "github-jwt")
        self.assertEqual(update["method"], "PATCH")
        self.assertTrue(update["url"].endswith("/api/v4/secrets/OPENMINDS_PROVIDER_SESSION"))
        self.assertEqual(update["headers"]["Authorization"], "Bearer infisical-access")
        payload = json.loads(update["body"])
        self.assertEqual(payload["projectId"], "project-1")
        self.assertEqual(payload["environment"], "prod")
        self.assertIn("refresh-token", payload["secretValue"])
        self.assertEqual(oidc["timeout"], 30.0)

    def test_missing_oidc_environment_is_error(self) -> None:
        provider = GitHubOidcTokenProvider({}, "aud")
        with self.assertRaisesRegex(InfisicalError, "unavailable"):
            provider.fetch()

    def test_login_failure_is_error(self) -> None:
        writer, _ = self.build(
            [response(200, {"value": "jwt"}), response(403, {"message": "denied"})]
        )
        with self.assertRaisesRegex(InfisicalError, "HTTP 403"):
            writer.write_session(SessionState("r"))

    def test_secret_update_failure_is_error(self) -> None:
        writer, _ = self.build(
            [
                response(200, {"value": "jwt"}),
                response(200, {"accessToken": "token"}),
                response(500, {"message": "boom"}),
            ]
        )
        with self.assertRaisesRegex(InfisicalError, "HTTP 500"):
            writer.write_session(SessionState("r"))


if __name__ == "__main__":
    unittest.main()
