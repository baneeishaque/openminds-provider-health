"""Live-test harness for notification channels with placeholder-safe defaults."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Mapping, Sequence

from .capabilities import capability_matrix
from .notifications import Dispatcher, NotificationEvent, Sender, default_senders
from .settings import ALL_CHANNELS


def synthetic_event() -> NotificationEvent:
    """Build a representative event for channel contract testing."""
    return NotificationEvent(
        domain="ops",
        severity="warning",
        summary="Synthetic OpenMinds notification test",
        dedupe_key="openminds:ops:notification-test",
        error_name="SyntheticError",
        error_message="Synthetic failure: upstream returned HTTP 503",
        http_status=503,
        error_code="upstream_unavailable",
        stack_trace=(
            "Traceback (most recent call last):\n"
            '  File "probe.py", line 12, in run\n'
            "    raise SyntheticError('upstream unavailable')\n"
            "SyntheticError: upstream unavailable"
        ),
        context={"model": "gpt-6.1-sol", "attempts": 3, "nested": {"phase": "probe"}},
        metrics={"latency_ms": 812, "models_failed": 1},
        workflow_url="https://github.com/OWNER/REPO/actions/runs/0",
        artifact_url="https://github.com/OWNER/REPO/actions/runs/0/artifacts/0",
        docs_url="https://openminds.one",
        support_url="https://openminds.one",
        recovery="Inspect the synthetic artifact; no action is required.",
    )


def validate_channels(channels: Sequence[str]) -> list[str]:
    """Validate and deduplicate requested channel names."""
    unknown = sorted(set(channels) - set(ALL_CHANNELS))
    if unknown:
        raise ValueError(f"unknown channels: {', '.join(unknown)}")
    if not channels:
        raise ValueError("at least one channel is required")
    return list(dict.fromkeys(channels))


def run_channel_tests(
    channels: Sequence[str],
    env: Mapping[str, str],
    senders: Mapping[str, Sender] | None = None,
) -> dict[str, object]:
    """Send one synthetic event per channel and require every requested channel to succeed."""
    selected = validate_channels(channels)
    dispatcher = Dispatcher(senders or default_senders(env))
    results = dispatcher.dispatch(synthetic_event(), selected)
    return {
        "ok": all(result.status == "sent" for result in results),
        "requested": selected,
        "results": [
            {"channel": item.channel, "status": item.status, "detail": item.detail}
            for item in results
        ],
    }


def list_channels() -> dict[str, object]:
    """Return every channel and its static adapter family."""
    matrix = capability_matrix()
    return {
        "count": len(matrix),
        "channels": [
            {"channel": name, "adapter": matrix[name]} for name in sorted(matrix)
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--channels", help="Comma-separated channel names")
    scope.add_argument("--list", action="store_true", help="List channels without sending")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    args = parser.parse_args()
    if args.list:
        result = list_channels()
        if args.format == "json":
            print(json.dumps(result, indent=2, sort_keys=True))
        else:
            for item in result["channels"]:
                print(f"{item['channel']}: {item['adapter']}")
        return 0
    try:
        result = run_channel_tests(
            [item for item in args.channels.split(",") if item],
            dict(os.environ),
        )
    except ValueError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for item in result["results"]:
            print(f"{item['channel']}: {item['status']} {item['detail']}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
