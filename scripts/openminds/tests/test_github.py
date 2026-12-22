"""Tests for GitHub CLI automation."""

from __future__ import annotations

import base64
import json
import subprocess
import unittest

from scripts.openminds.github import GitHubClient, GitHubError


class FakeRunner:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, argv, input=None, capture_output=None, text=None, timeout=None, env=None, check=None):
        self.calls.append({"argv": argv, "input": input, "env": env})
        if not self.responses:
            raise AssertionError(f"unexpected call: {argv}")
        returncode, stdout, stderr = self.responses.pop(0)
        return subprocess.CompletedProcess(argv, returncode, stdout, stderr)


class GitHubTests(unittest.TestCase):
    def test_prepare_catalog_pr_creates_branch_file_and_pr(self) -> None:
        runner = FakeRunner(
            [
                (0, json.dumps({"default_branch": "main"}), ""),
                (0, json.dumps({"object": {"sha": "base123"}}), ""),
                (1, "", "gh: Not Found (HTTP 404)"),
                (0, json.dumps({"ref": "refs/heads/auto"}), ""),
                (0, json.dumps({"sha": "file123"}), ""),
                (0, json.dumps({"commit": {"sha": "commit123"}}), ""),
                (0, "[]", ""),
                (0, json.dumps({"number": 9, "html_url": "https://github.com/o/r/pull/9"}), ""),
            ]
        )
        client = GitHubClient("o/r", token="secret-token", runner=runner)
        result = client.prepare_catalog_pr(
            path="opencode/config/opencode.json",
            branch="automation/openminds-catalog-abc",
            content='{"provider":{}}\n',
            commit_message="chore(openminds): sync catalog",
            pr_title="chore(openminds): sync catalog",
            pr_body="body",
        )
        self.assertEqual(result["number"], 9)
        put_call = next(call for call in runner.calls if call["argv"][2:4] == ["--method", "PUT"])
        payload = json.loads(put_call["input"])
        self.assertEqual(base64.b64decode(payload["content"]).decode(), '{"provider":{}}\n')
        self.assertEqual(payload["sha"], "file123")
        self.assertNotIn("secret-token", " ".join(put_call["argv"]))
        self.assertEqual(put_call["env"]["GH_TOKEN"], "secret-token")

    def test_existing_pr_is_reused(self) -> None:
        runner = FakeRunner(
            [
                (0, json.dumps({"default_branch": "main"}), ""),
                (0, json.dumps({"object": {"sha": "base123"}}), ""),
                (0, json.dumps({"object": {"sha": "branch123"}}), ""),
                (1, "", "gh: Not Found (HTTP 404)"),
                (0, json.dumps({"commit": {"sha": "commit123"}}), ""),
                (0, json.dumps([{"number": 3, "html_url": "url"}]), ""),
            ]
        )
        client = GitHubClient("o/r", runner=runner)
        result = client.prepare_catalog_pr(
            path="p", branch="b", content="c", commit_message="m", pr_title="t", pr_body="b"
        )
        self.assertEqual(result["number"], 3)
        self.assertFalse(any(call["argv"][2:4] == ["--method", "POST"] and "pulls" in call["argv"][-1] for call in runner.calls))

    def test_api_failure_raises(self) -> None:
        runner = FakeRunner([(1, "", "boom")])
        with self.assertRaisesRegex(GitHubError, "boom"):
            GitHubClient("o/r", runner=runner).api("GET", "repos/o/r")


if __name__ == "__main__":
    unittest.main()
