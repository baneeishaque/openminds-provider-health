# OpenMinds Probe Package Contract

## Purpose

Own the Python package that implements the OpenMinds health checks.

## Ownership

- `canonical.py`: catalog canonicalization, stamps, and diffs.
- `redaction.py`: recursive secret redaction.
- `api.py`: timeout-bounded HTTP primitives.
- `balance.py`: external-session balance state machine.
- `protocol_matrix.py`: protocol route and model probes.
- `availability.py`: budgeted model probes.
- `opencode_smoke.py`: isolated OpenCode subprocess tests.
- `notifications.py`: normalized events and channel adapters.
- `config_pr.py`: drift summaries and PR body generation.
- `local_schedule.py`: optional macOS launchd plist generation for local diagnostics.
- `run_health_check.py`: CLI entrypoint shared by Actions and local dry runs.

## Local Contracts

- No module prints credentials or writes live balances.
- Every network call has a timeout.
- Tests inject fakes; unit tests perform no live network, model, or
  notification calls.
- A failed optional feature is reported explicitly, never silently
  ignored.
