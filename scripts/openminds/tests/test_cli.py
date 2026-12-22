"""Subprocess test for the shared CLI entrypoint."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.openminds.api import HttpResponse
from scripts.openminds.availability import ProbeResult
from scripts.openminds.health import LocalConfigState, run_health_check
from scripts.openminds.infisical import InfisicalOidcSecretWriter
from scripts.openminds.notifications import CHANNELS, Delivery
from scripts.openminds.protocol_matrix import DEFAULT_PROTOCOLS
from scripts.openminds.run_health_check import build_live_dependencies
from scripts.openminds.settings import Settings

ROOT = Path(__file__).resolve().parents[3]


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)

    def request(self, method, url, headers, body, timeout):
        if not self.responses:
            raise AssertionError("unexpected request")
        return self.responses.pop(0)


class CliTests(unittest.TestCase):
    def test_dry_run_is_offline_and_secret_free(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "scripts.openminds.run_health_check", "--mode", "dry-run"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["mode"], "dry-run")
        self.assertEqual(payload["channels_registered"], len(CHANNELS))
        self.assertEqual(payload["protocols"], [spec.name for spec in DEFAULT_PROTOCOLS])
        self.assertNotIn("sk-", result.stdout)
        self.assertNotIn("eyJ", result.stdout)

    def test_live_requires_confirmation(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "scripts.openminds.run_health_check", "--mode", "live"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--confirm-live", result.stderr)

    def test_live_dependencies_require_api_key(self) -> None:
        with self.assertRaisesRegex(ValueError, "OPENMINDS_API_KEY"):
            build_live_dependencies(Settings(refresh_token="r"), {})

    def test_live_dependencies_with_injected_effects(self) -> None:
        transport = FakeTransport(
            [
                HttpResponse(200, {}, b'{"data":{"access_token":"a"}}', "u"),
                HttpResponse(200, {}, b'{"data":{"balance":100,"status":"active"}}', "u"),
                HttpResponse(200, {}, b'{"data":[{"id":"gpt-6.1-sol"}]}', "u"),
            ]
        )
        settings = Settings(api_key="sk-test", refresh_token="r")
        dependencies = build_live_dependencies(
            settings,
            {"OPENMINDS_PROVIDER_SESSION": '{"refresh_token":"r"}'},
            transport=transport,
            protocol_probe=lambda spec: (200, "ok"),
            model_probe=lambda model: ProbeResult(model, 200, True, 1.0),
            opencode_runner=lambda: [],
            notifier=lambda event, channels: [Delivery("email", "sent")],
            local_state=LocalConfigState(
                visible_models=frozenset({"gpt-6.1-sol"}),
                auth_providers=frozenset({"openminds"}),
                ledger_labels=("OpenMinds key",),
            ),
        )
        report = run_health_check(dependencies)
        self.assertTrue(report.ok)
        self.assertEqual(report.deliveries[0].status, "sent")

    def test_live_dependencies_build_infisical_writer_from_oidc_env(self) -> None:
        settings = Settings(api_key="sk-test", refresh_token="r")
        dependencies = build_live_dependencies(
            settings,
            {
                "OPENMINDS_PROVIDER_SESSION": '{"refresh_token":"r"}',
                "ACTIONS_ID_TOKEN_REQUEST_URL": "https://oidc.test",
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "request",
                "INFISICAL_IDENTITY_ID": "identity",
                "INFISICAL_PROJECT_ID": "project",
                "INFISICAL_ENVIRONMENT": "prod",
            },
        )
        self.assertIsInstance(dependencies.session_store.writer, InfisicalOidcSecretWriter)


if __name__ == "__main__":
    unittest.main()
