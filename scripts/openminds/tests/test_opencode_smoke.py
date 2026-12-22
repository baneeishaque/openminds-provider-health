"""Tests for the isolated OpenCode smoke harness."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.openminds.opencode_smoke import (
    SmokeCase,
    build_env,
    run_case,
    run_smoke_suite,
    write_scratch_config,
)

BASE = Path(os.environ.get("TEST_ARTIFACT_DIR", ".")).resolve()


class SmokeTests(unittest.TestCase):
    def test_env_is_isolated(self) -> None:
        env = build_env(
            scratch_root=Path("/tmp/scratch"),
            config=Path("/tmp/scratch/opencode.json"),
            api_key="sk-test",
            parent={"PATH": "/bin"},
        )
        self.assertEqual(env["OPENCODE_DISABLE_PROJECT_CONFIG"], "1")
        self.assertEqual(env["XDG_DATA_HOME"], "/tmp/scratch/xdg-data")
        self.assertEqual(env["OPENMINDS_API_KEY"], "sk-test")

    def test_run_case_reports_marker_and_redacts(self) -> None:
        def runner(command, cwd, env, timeout):
            self.assertEqual(command[0:3], ["opencode", "run", "--model"])
            return subprocess.CompletedProcess(command, 0, stdout="OK sk-abcdefgh12345", stderr="")

        case = SmokeCase("empty", Path("."), "Reply OK", "OK")
        result = run_case(case, env={}, runner=runner)
        self.assertTrue(result["ok"])
        self.assertNotIn("sk-abcdefgh12345", result["output_tail"])

    def test_run_case_fails_on_marker_or_exit(self) -> None:
        def runner(command, cwd, env, timeout):
            return subprocess.CompletedProcess(command, 1, stdout="wrong", stderr="boom")

        result = run_case(SmokeCase("empty", Path("."), "Reply OK", "OK"), env={}, runner=runner)
        self.assertFalse(result["ok"])
        self.assertFalse(result["marker_ok"])

    def test_scratch_config_is_minimal_and_isolated(self) -> None:
        with tempfile.TemporaryDirectory(dir=BASE) as directory:
            path = write_scratch_config(
                Path(directory), base_url="https://openminds.one/v1", models=["a", "b"]
            )
            payload = json.loads(path.read_text())
            self.assertEqual(payload["model"], "openminds/a")
            self.assertEqual(set(payload["provider"]["openminds"]["models"]), {"a", "b"})
            self.assertEqual(payload["share"], "disabled")

    def test_run_smoke_suite_empty_and_ai_suite(self) -> None:
        calls = []

        def runner(command, cwd, env, timeout):
            calls.append({"command": command, "cwd": cwd, "env": env})
            marker = "OK" if str(cwd).endswith("empty-project") else "# 🤖 AI-Agents"
            return subprocess.CompletedProcess(command, 0, stdout=marker, stderr="")

        with tempfile.TemporaryDirectory(dir=BASE) as directory:
            root = Path(directory)
            ai_suite = root / "ai-suite"
            ai_suite.mkdir()
            results = run_smoke_suite(
                scratch_root=root,
                api_key="sk-test",
                base_url="https://openminds.one/v1",
                models=["gpt"],
                ai_suite_path=ai_suite,
                parent_env={"PATH": "/bin"},
                runner=runner,
            )
        self.assertEqual([result["name"] for result in results], ["empty", "ai-suite"])
        self.assertTrue(all(result["ok"] for result in results))
        self.assertEqual(calls[0]["env"]["OPENCODE_DISABLE_PROJECT_CONFIG"], "1")
        self.assertEqual(calls[0]["command"], ["opencode", "run", "--model", "openminds/gpt", "Reply with exactly: OK"])

    def test_run_smoke_suite_requires_model(self) -> None:
        with self.assertRaises(ValueError):
            run_smoke_suite(
                scratch_root=BASE,
                api_key="k",
                base_url="u",
                models=[],
                ai_suite_path=None,
                parent_env={},
            )


if __name__ == "__main__":
    unittest.main()
