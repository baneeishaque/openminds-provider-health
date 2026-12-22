"""Tests for end-to-end health orchestration."""

from __future__ import annotations

import unittest

from scripts.openminds.api import HttpResponse, JsonApi
from scripts.openminds.availability import ProbeResult
from scripts.openminds.health import (
    HealthDependencies,
    HealthError,
    LocalConfigState,
    run_health_check,
)
from scripts.openminds.notifications import Delivery
from scripts.openminds.protocol_matrix import DEFAULT_PROTOCOLS
from scripts.openminds.secrets import MemorySecretStore, SessionSecretStore
from scripts.openminds.state import HealthSnapshot


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, headers, body, timeout):
        self.calls.append({"method": method, "url": url, "headers": dict(headers), "body": body})
        if not self.responses:
            raise AssertionError("unexpected request")
        return self.responses.pop(0)


def response(status, body):
    return HttpResponse(status, {}, body, "https://openminds.one/v1/test")


def deps(*, balance=10.0, models=None, probe=None, opencode=None, previous=None):
    models = models or [{"id": "a"}, {"id": "b"}]
    transport = FakeTransport(
        [
            response(200, b'{"data":{"access_token":"access","refresh_token":"rotated"}}'),
            response(200, f'{{"data":{{"balance":{balance},"frozen_balance":0,"status":"active","role":"user"}}}}'.encode()),
            response(200, __import__("json").dumps({"data": models}).encode()),
        ]
    )
    memory = MemorySecretStore({"openminds/provider-session": '{"refresh_token":"refresh"}'})
    deliveries = []

    def notifier(event, channels):
        deliveries.append((event, channels))
        return [Delivery("email", "sent")]

    return HealthDependencies(
        api=JsonApi("https://openminds.one", transport=transport),
        api_key="sk-test",
        session_store=SessionSecretStore(memory, memory),
        protocol_probe=lambda spec: (200, "ok") if spec.name == "responses" else (404, "unsupported"),
        model_probe=probe or (lambda model: ProbeResult(model, 200, True, 1.0)),
        opencode_runner=opencode or (lambda: [{"name": "empty", "ok": True, "exit_code": 0}]),
        notifier=notifier,
        local_state=LocalConfigState(
            visible_models=frozenset({"a", "b"}),
            blacklist=frozenset(),
            auth_providers=frozenset({"openminds"}),
            ledger_labels=("OpenMinds key",),
            provider_disabled=False,
        ),
        previous=previous,
        channels=("email",),
    )


class HealthTests(unittest.TestCase):
    def test_critical_balance_and_catalog_change(self) -> None:
        previous = HealthSnapshot(catalog_sha256="old", models=[{"id": "a"}], protocol_matrix={})
        report = run_health_check(deps(balance=10, previous=previous))
        self.assertEqual(report.event.severity, "critical")
        self.assertEqual([model["id"] for model in report.catalog_diff.added], ["b"])
        self.assertEqual(report.protocol_matrix["responses"], "supported")
        self.assertIn("catalog_sha256", report.event.context)
        self.assertEqual(report.deliveries[0].channel, "email")
        self.assertEqual(len(report.snapshot.models), 2)

    def test_info_when_everything_is_healthy(self) -> None:
        previous = HealthSnapshot(
            catalog_sha256="same",
            models=[{"id": "a"}, {"id": "b"}],
            protocol_matrix={
                spec.name: "supported" if spec.name == "responses" else "unsupported_endpoint"
                for spec in DEFAULT_PROTOCOLS
            },
        )
        report = run_health_check(deps(balance=100, previous=previous))
        self.assertEqual(report.event.severity, "info")
        self.assertTrue(report.ok)

    def test_probe_exception_is_reported(self) -> None:
        def broken(model):
            raise TimeoutError("slow")

        report = run_health_check(deps(balance=100, probe=broken))
        self.assertEqual(report.probe_summary["failed"], ["a", "b"])

    def test_catalog_failure_raises(self) -> None:
        transport = FakeTransport(
            [
                response(200, b'{"data":{"access_token":"a"}}'),
                response(200, b'{"data":{"balance":100}}'),
                response(500, b'{"error":"down"}'),
            ]
        )
        args = deps()
        failing = HealthDependencies(**{**args.__dict__, "api": JsonApi("https://openminds.one", transport=transport)})
        with self.assertRaises(HealthError):
            run_health_check(failing)


if __name__ == "__main__":
    unittest.main()
