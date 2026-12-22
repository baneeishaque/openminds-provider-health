# OpenMinds Test Contract

## Purpose

Own offline regression tests and fixtures for the probe package.

## Local Contracts

- No live network, model, OpenCode, notification, or secret-manager calls.
- Use injected fakes and deterministic fixtures.
- Temporary test roots must be created under an existing session scratch
  directory supplied by the caller.
- Tests must never print credentials or real account balances.
