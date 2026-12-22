# Workflow Contract

## Purpose

Own GitHub Actions orchestration for OpenMinds provider health.

## Local Contracts

- Workflows never print, echo, or upload secrets; mask every credential.
- Pin every third-party action to a full commit SHA.
- Request the minimum permissions per job.
- Live jobs use a protected environment and external secret manager through OIDC.
- The schedule stays disabled until the rollout gates in the implementation
  plan pass.
- Dry-run mode must be offline and secret-free.

## Verification

- Parse YAML before commit.
- Run `actionlint` when available.
- Dispatch only `dry-run` until the live gates are approved.
