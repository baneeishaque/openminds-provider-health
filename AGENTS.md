# OpenMinds Provider Health Contract

## Purpose

Own the scheduled health checks for the OpenMinds OpenCode provider: canonical
model snapshots, protocol and availability probes, balance monitoring, isolated
OpenCode smoke tests, notifications, and reviewed catalog PR preparation.

## Ownership

- `.github/workflows/` owns scheduled and manual orchestration.
- `scripts/openminds/` owns the executable probe package and CLI entrypoint.
- `scripts/openminds/tests/` owns offline regression tests and fixtures.
- `state/` owns committed canonical snapshots only; live balances and
  credentials never belong here.

## Local Contracts

- Never print, commit, or upload API keys, bearer tokens, refresh tokens,
  passwords, cookies, or authorization headers.
- Read secrets from the external manager via OIDC. A missing secret is an error;
  there is no fallback.
- Use `/v1/models` as the canonical model-ID source.
- Use the verified Responses-compatible OpenAI protocol with streaming for
  OpenMinds model probes.
- Mark unusable models as failed; never silently drop them.
- Keep live notification adapters disabled until credentials are supplied and a
  live test passes.
- Do not auto-merge catalog PRs.
- Preserve unrelated working-tree changes and never touch `.DS_Store`.

## Work Guidance

Run only offline tests and dry-run modes locally. Live probes, live
notifications, scheduled execution, secret persistence, and pushes require
explicit authorization.

## Verification

```bash
mise x python -- python -m unittest discover -s scripts/openminds/tests -v
mise x python -- python -m scripts.openminds.run_health_check --mode dry-run
/opt/homebrew/bin/markdownlint-cli2 README.md AGENTS.md
```

## Child DOX Index

- `scripts/openminds/AGENTS.md` owns the probe package contract.
- `scripts/openminds/tests/AGENTS.md` owns offline test fixtures and isolation.
- `.github/workflows/AGENTS.md` owns workflow permissions and secret boundaries.
