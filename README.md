# OpenMinds Provider Health

Scheduled health checks for the OpenMinds OpenCode provider.

The project tracks the canonical model catalog, protocol availability, model
probes, balance state, and isolated OpenCode smoke tests. It prepares reviewed
pull requests for catalog changes; it never merges them automatically.

## Safety

- Secrets come from an external secret manager through OIDC. There is no
  GitHub-secret or PAT fallback.
- API keys, bearer tokens, refresh tokens, and passwords must never appear in
  logs, summaries, or uploaded artifacts.
- Model probes are budgeted and use the smallest possible output.
- Live notification channels stay disabled until their placeholder credentials
  are replaced and their live test passes.

## Layout

```text
.github/workflows/       GitHub Actions workflows
scripts/openminds/       probe package and CLI entrypoint
state/                   committed canonical snapshots
tests/                   offline fixtures and regression tests
```

## Local verification

```bash
mise x python -- python -m unittest discover -s scripts/openminds/tests -v
mise x python -- python -m scripts.openminds.run_health_check --mode dry-run
```

## Required configuration

Placeholders are documented in `scripts/openminds/settings.py`. Populate them
through the external secret manager or environment when running locally.
