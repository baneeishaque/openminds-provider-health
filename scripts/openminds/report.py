"""Redacted report rendering for logs, artifacts, and step summaries."""

from __future__ import annotations

from typing import Any

from .health import HealthReport


def report_payload(report: HealthReport) -> dict[str, Any]:
    """Return a JSON-safe, redacted report payload."""
    return {
        "ok": report.ok,
        "severity": report.event.severity,
        "balance": report.balance.as_dict(),
        "catalog_sha256": report.catalog_sha256,
        "catalog_diff": {
            "added": [model["id"] for model in report.catalog_diff.added],
            "removed": [model["id"] for model in report.catalog_diff.removed],
            "changed": len(report.catalog_diff.changed),
        },
        "protocol_matrix": report.protocol_matrix,
        "protocol_diff": report.protocol_diff,
        "probe_summary": report.probe_summary,
        "opencode_results": list(report.opencode_results),
        "drift": report.drift.as_dict(),
        "event": report.event.payload(),
        "deliveries": [
            {"channel": item.channel, "status": item.status, "detail": item.detail}
            for item in report.deliveries
        ],
        "snapshot": report.snapshot.as_dict(),
    }


def summary_markdown(report: HealthReport) -> str:
    """Render a compact GitHub step summary without secrets."""
    payload = report_payload(report)
    diff = payload["catalog_diff"]
    probes = payload["probe_summary"]
    lines = [
        "### OpenMinds provider health",
        "",
        f"- Severity: **{payload['severity']}**",
        f"- Balance: `{payload['balance']['balance']}` (frozen `{payload['balance']['frozen_balance']}`)",
        f"- Catalog: `{payload['catalog_sha256'][:16]}`",
        f"- Catalog diff: added `{len(diff['added'])}`, removed `{len(diff['removed'])}`, changed `{diff['changed']}`",
        f"- Probes: `{probes.get('ok', 0)}/{probes.get('total', 0)}` ok",
        f"- Drift: `{'yes' if report.drift.has_drift else 'no'}`",
        "",
        "| OpenCode case | Result |",
        "| :--- | :--- |",
    ]
    for item in payload["opencode_results"]:
        lines.append(f"| {item.get('name')} | {'PASS' if item.get('ok') else 'FAIL'} |")
    lines.extend(["", "| Channel | Status |", "| :--- | :--- |"])
    for item in payload["deliveries"]:
        lines.append(f"| {item['channel']} | {item['status']} |")
    lines.append("")
    event = payload["event"]
    lines.append(f"Error context: `{event['error']['message'] or 'none'}`")
    lines.append(f"Dedupe: `{event['dedupe_key']}`")
    return "\n".join(lines) + "\n"
