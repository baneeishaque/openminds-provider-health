"""Shared CLI entrypoint for GitHub Actions and local dry runs."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .api import JsonApi, UrllibTransport
from .availability import ProbeResult
from .health import HealthDependencies, LocalConfigState, run_health_check
from .infisical import (
    GitHubOidcTokenProvider,
    InfisicalOidcClient,
    InfisicalOidcSecretWriter,
)
from .notifications import (
    CHANNELS,
    Delivery,
    Dispatcher,
    NotificationEvent,
    default_senders,
    render_event,
)
from .opencode_smoke import run_smoke_suite
from .protocol_matrix import DEFAULT_PROTOCOLS, ProtocolSpec
from .report import report_payload, summary_markdown
from .secrets import EnvironmentSecretProvider, SessionSecretStore
from .settings import Settings
from .state import load_snapshot, write_snapshot


def dry_run(settings: Settings) -> dict[str, Any]:
    """Return a secret-free summary of the loaded configuration."""
    event = NotificationEvent(
        domain="ops",
        severity="info",
        summary="OpenMinds provider-health dry run",
        dedupe_key="openminds:ops:dry-run",
        docs_url="https://openminds.one",
    )
    rendered = {
        channel.name: len(render_event(event, channel)) for channel in CHANNELS
    }
    return {
        "mode": "dry-run",
        "base_url": settings.base_url,
        "secret_backend": settings.secret_backend,
        "dry_run": settings.dry_run,
        "thresholds": {
            "warning": settings.warn_balance,
            "critical": settings.critical_balance,
        },
        "channels_requested": list(settings.channels),
        "channels_registered": len(CHANNELS),
        "channel_render_lengths": rendered,
        "protocols": [spec.name for spec in DEFAULT_PROTOCOLS],
        "senders_configured": sum(
            1
            for sender in default_senders({}).values()
            if sender.__class__.__name__ != "PlaceholderSender"
        ),
        "api_key_present": settings.api_key is not None,
        "refresh_token_present": settings.refresh_token is not None,
    }


def offline_fixture(fixture: Path) -> dict[str, Any]:
    """Load a canonical catalog fixture and summarize it without network access."""
    payload = json.loads(fixture.read_text())
    models = payload.get("data", payload)
    if not isinstance(models, list):
        raise ValueError("fixture must contain a data array or a model array")
    ids = [model.get("id") for model in models if isinstance(model, dict)]
    if any(not isinstance(model_id, str) or not model_id for model_id in ids):
        raise ValueError("every fixture model requires an id")
    return {"models": len(ids), "ids": sorted(ids)}


def _csv(name: str, env: Mapping[str, str]) -> tuple[str, ...]:
    return tuple(item for item in env.get(name, "").split(",") if item)


def build_live_dependencies(
    settings: Settings,
    env: Mapping[str, str],
    *,
    transport: Any | None = None,
    protocol_probe: Callable[[ProtocolSpec], tuple[int, str]] | None = None,
    model_probe: Callable[[str], ProbeResult] | None = None,
    opencode_runner: Callable[[], Sequence[Mapping[str, Any]]] | None = None,
    notifier: Callable[[NotificationEvent, list[str]], Sequence[Delivery]] | None = None,
    local_state: LocalConfigState | None = None,
    previous_path: Path | None = None,
) -> HealthDependencies:
    """Build live dependencies with injectable transport and side effects."""
    if not settings.api_key:
        raise ValueError("OPENMINDS_API_KEY is required for live mode")
    if not settings.refresh_token:
        raise ValueError("OPENMINDS_REFRESH_TOKEN is required for live mode")
    api = JsonApi(settings.base_url, transport=transport or UrllibTransport())

    def default_protocol_probe(spec: ProtocolSpec) -> tuple[int, str]:
        response = api.request(spec.method, spec.path, payload=spec.body)
        return response.status, response.body.decode("utf-8", errors="replace")[:800]

    def default_model_probe(model_id: str) -> ProbeResult:
        started = time.monotonic()
        response = api.post(
            "/v1/responses",
            headers={"Authorization": f"Bearer {settings.api_key}"},
            payload={
                "model": model_id,
                "input": "Reply with OK",
                "stream": True,
                "max_output_tokens": 8,
                "store": False,
            },
        )
        latency = (time.monotonic() - started) * 1000
        error_code = None
        if response.status >= 400:
            try:
                payload = response.json()
                error_code = payload.get("error", {}).get("code")
            except Exception:
                error_code = "http_error"
        return ProbeResult(model_id, response.status, 200 <= response.status < 300, latency, error_code)

    def default_notifier(event: NotificationEvent, channels: list[str]) -> Sequence[Delivery]:
        return Dispatcher(default_senders(env)).dispatch(event, channels)

    def default_opencode_runner() -> Sequence[Mapping[str, Any]]:
        if env.get("OPENMINDS_OPENCODE_SMOKE") != "1":
            return []
        scratch = env.get("OPENMINDS_SCRATCH_DIR", "")
        if not scratch:
            raise ValueError("OPENMINDS_SCRATCH_DIR is required for OpenCode smoke tests")
        smoke_models = _csv("OPENMINDS_SMOKE_MODELS", env) or ("gpt-6.1-sol",)
        ai_suite = Path(env.get("OPENMINDS_AI_SUITE_PATH", "/Users/dk/lab-data/ai-suite"))
        return run_smoke_suite(
            scratch_root=Path(scratch),
            api_key=settings.api_key or "",
            base_url=settings.base_url,
            models=smoke_models,
            ai_suite_path=ai_suite,
            parent_env=env,
        )

    writer = None
    required_writer_env = (
        "ACTIONS_ID_TOKEN_REQUEST_URL",
        "ACTIONS_ID_TOKEN_REQUEST_TOKEN",
        "INFISICAL_IDENTITY_ID",
        "INFISICAL_PROJECT_ID",
        "INFISICAL_ENVIRONMENT",
    )
    if all(env.get(name) for name in required_writer_env):
        token_provider = GitHubOidcTokenProvider(
            env, audience=env.get("OPENMINDS_OIDC_AUDIENCE", "")
        )
        client = InfisicalOidcClient(
            env.get("INFISICAL_DOMAIN", "https://app.infisical.com"),
            env["INFISICAL_IDENTITY_ID"],
            organization_slug=env.get("INFISICAL_ORGANIZATION_SLUG") or None,
        )
        writer = InfisicalOidcSecretWriter(
            token_provider,
            client,
            project_id=env["INFISICAL_PROJECT_ID"],
            environment=env["INFISICAL_ENVIRONMENT"],
        )

    return HealthDependencies(
        api=api,
        api_key=settings.api_key,
        session_store=SessionSecretStore(EnvironmentSecretProvider(dict(env)), writer),
        protocol_probe=protocol_probe or default_protocol_probe,
        model_probe=model_probe or default_model_probe,
        opencode_runner=opencode_runner or default_opencode_runner,
        notifier=notifier or default_notifier,
        local_state=local_state
        or LocalConfigState(
            visible_models=frozenset(_csv("OPENMINDS_VISIBLE_MODELS", env)),
            blacklist=frozenset(_csv("OPENMINDS_BLACKLIST", env)),
            auth_providers=frozenset(_csv("OPENMINDS_AUTH_PROVIDERS", env)),
            ledger_labels=_csv("OPENMINDS_LEDGER_LABELS", env),
            provider_disabled=env.get("OPENMINDS_PROVIDER_DISABLED", "0") == "1",
        ),
        previous=load_snapshot(previous_path) if previous_path else None,
        warn_balance=settings.warn_balance,
        critical_balance=settings.critical_balance,
        max_model_calls=settings.max_model_calls,
        channels=settings.channels,
        base_url=settings.base_url,
    )


def live_report(
    settings: Settings,
    snapshot_path: Path | None,
    artifact_path: Path | None = None,
    summary_path: Path | None = None,
) -> dict[str, Any]:
    """Run live checks, persist optional outputs, and return JSON-safe data."""
    dependencies = build_live_dependencies(
        settings,
        os.environ,
        previous_path=snapshot_path,
    )
    report = run_health_check(dependencies)
    if snapshot_path:
        write_snapshot(snapshot_path, report.snapshot)
    payload = report_payload(report)
    if artifact_path:
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    if summary_path:
        with summary_path.open("a", encoding="utf-8") as stream:
            stream.write(summary_markdown(report))
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=("dry-run", "offline-fixtures", "live"), default="dry-run"
    )
    parser.add_argument("--fixture", type=Path)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--artifact", type=Path)
    parser.add_argument("--step-summary", type=Path)
    parser.add_argument("--confirm-live", action="store_true")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    args = parser.parse_args()
    settings = Settings.from_env()
    if args.mode == "offline-fixtures":
        if args.fixture is None:
            parser.error("--fixture is required for offline-fixtures")
        result = {"mode": "offline-fixtures", "fixture": offline_fixture(args.fixture)}
    elif args.mode == "live":
        if not args.confirm_live:
            print("ERROR: live mode requires --confirm-live", file=sys.stderr)
            return 2
        try:
            result = live_report(settings, args.snapshot, args.artifact, args.step_summary)
        except (ValueError, RuntimeError) as error:
            print(f"ERROR: {error}", file=sys.stderr)
            return 2
    else:
        result = dry_run(settings)
        if args.artifact:
            args.artifact.parent.mkdir(parents=True, exist_ok=True)
            args.artifact.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    if args.format == "json":
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for key, value in result.items():
            print(f"{key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
