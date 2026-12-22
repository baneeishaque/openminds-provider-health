"""Isolated OpenCode smoke-test harness."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Sequence

from .redaction import redact_string


@dataclass(frozen=True)
class SmokeCase:
    """One isolated OpenCode invocation."""

    name: str
    cwd: Path
    prompt: str
    expected_marker: str
    model: str = "openminds/gpt-6.1-sol"
    timeout_seconds: int = 120


def build_env(
    *,
    scratch_root: Path,
    config: Path,
    api_key: str,
    parent: Mapping[str, str],
) -> dict[str, str]:
    """Build an isolated environment; no real project config is loaded."""
    env = dict(parent)
    env.update(
        {
            "OPENMINDS_API_KEY": api_key,
            "OPENCODE_CONFIG": str(config),
            "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
            "XDG_CONFIG_HOME": str(scratch_root / "xdg-config"),
            "XDG_DATA_HOME": str(scratch_root / "xdg-data"),
            "XDG_CACHE_HOME": str(scratch_root / "xdg-cache"),
        }
    )
    return env


def default_runner(
    command: list[str], cwd: Path, env: Mapping[str, str], timeout: int
) -> subprocess.CompletedProcess[str]:
    """Run one bounded subprocess."""
    return subprocess.run(
        command,
        cwd=cwd,
        env=dict(env),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def run_case(
    case: SmokeCase,
    *,
    env: Mapping[str, str],
    runner: Callable[..., subprocess.CompletedProcess[str]] = default_runner,
) -> dict[str, object]:
    """Run a case and return bounded, redacted evidence."""
    result = runner(
        ["opencode", "run", "--model", case.model, case.prompt],
        case.cwd,
        env,
        case.timeout_seconds,
    )
    combined = (result.stdout or "") + (result.stderr or "")
    marker_ok = case.expected_marker in combined
    return {
        "name": case.name,
        "exit_code": result.returncode,
        "marker_ok": marker_ok,
        "ok": result.returncode == 0 and marker_ok,
        "output_tail": redact_string(combined[-2000:]),
    }


def write_scratch_config(
    root: Path,
    *,
    base_url: str,
    models: Sequence[str],
) -> Path:
    """Write a minimal isolated OpenCode provider config."""
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        "$schema": "https://opencode.ai/config.json",
        "autoupdate": False,
        "share": "disabled",
        "model": f"openminds/{models[0]}",
        "small_model": f"openminds/{models[0]}",
        "permission": {"edit": "deny", "webfetch": "deny", "websearch": "deny"},
        "provider": {
            "openminds": {
                "name": "OpenMinds",
                "npm": "@ai-sdk/openai",
                "api": base_url,
                "models": {
                    model: {"name": model, "limit": {"context": 1050000, "output": 128000}}
                    for model in models
                },
            }
        },
    }
    path = root / "opencode.json"
    path.write_text(json.dumps(payload, indent=2) + "\n")
    return path


def run_smoke_suite(
    *,
    scratch_root: Path,
    api_key: str,
    base_url: str,
    models: Sequence[str],
    ai_suite_path: Path | None,
    parent_env: Mapping[str, str],
    runner: Callable[..., subprocess.CompletedProcess[str]] = default_runner,
) -> list[dict[str, object]]:
    """Run empty-folder and optional ai-suite cases with isolated config."""
    if not models:
        raise ValueError("at least one smoke model is required")
    empty = scratch_root / "empty-project"
    empty.mkdir(parents=True, exist_ok=True)
    config = write_scratch_config(scratch_root / "config", base_url=base_url, models=models)
    env = build_env(scratch_root=scratch_root, config=config, api_key=api_key, parent=parent_env)
    cases = [
        SmokeCase(
            "empty",
            empty,
            "Reply with exactly: OK",
            "OK",
            model=f"openminds/{models[0]}",
        )
    ]
    if ai_suite_path is not None and ai_suite_path.is_dir():
        cases.append(
            SmokeCase(
                "ai-suite",
                ai_suite_path,
                "Read README.md and reply with only its first Markdown heading.",
                "# 🤖 AI-Agents",
                model=f"openminds/{models[0]}",
            )
        )
    return [run_case(case, env=env, runner=runner) for case in cases]
