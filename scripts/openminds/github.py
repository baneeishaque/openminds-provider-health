"""GitHub repository and pull-request automation through the gh CLI."""

from __future__ import annotations

import base64
import json
import os
import subprocess
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

Runner = Callable[..., subprocess.CompletedProcess[str]]


class GitHubError(RuntimeError):
    """A gh CLI operation failed."""


@dataclass
class GitHubClient:
    """Minimal GitHub REST operations with the token kept out of argv."""

    repo: str
    token: str = field(default="", repr=False)
    runner: Runner = subprocess.run
    timeout: int = 60

    def _run(self, argv: list[str], data: str | None = None) -> str:
        env = dict(os.environ)
        if self.token:
            env["GH_TOKEN"] = self.token
        result = self.runner(
            argv,
            input=data,
            capture_output=True,
            text=True,
            timeout=self.timeout,
            env=env,
            check=False,
        )
        if result.returncode:
            raise GitHubError((result.stderr or result.stdout or "gh failed").strip()[:1000])
        return result.stdout

    def api(self, method: str, path: str, payload: Mapping[str, Any] | None = None) -> Any:
        argv = ["gh", "api", "--method", method, path]
        data = None
        if payload is not None:
            argv.extend(["--input", "-"])
            data = json.dumps(payload)
        output = self._run(argv, data)
        return json.loads(output) if output.strip() else None

    def default_branch(self) -> str:
        return str(self.api("GET", f"repos/{self.repo}")["default_branch"])

    def branch_sha(self, branch: str) -> str | None:
        status, payload = self._try_api("GET", f"repos/{self.repo}/git/ref/heads/{branch}")
        return str(payload["object"]["sha"]) if status == 200 and payload else None

    def _try_api(self, method: str, path: str, payload: Any = None) -> tuple[int, Any]:
        try:
            return 200, self.api(method, path, payload)
        except GitHubError as error:
            if "HTTP 404" in str(error) or "Not Found" in str(error):
                return 404, None
            raise

    def ensure_branch(self, branch: str, base_sha: str) -> bool:
        if self.branch_sha(branch):
            return False
        self.api(
            "POST",
            f"repos/{self.repo}/git/refs",
            {"ref": f"refs/heads/{branch}", "sha": base_sha},
        )
        return True

    def file_sha(self, path: str, branch: str) -> str | None:
        status, payload = self._try_api(
            "GET", f"repos/{self.repo}/contents/{path}?ref={branch}"
        )
        return str(payload["sha"]) if status == 200 and payload else None

    def put_file(
        self, path: str, branch: str, content: str, message: str, sha: str | None
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "message": message,
            "content": base64.b64encode(content.encode()).decode(),
            "branch": branch,
        }
        if sha:
            payload["sha"] = sha
        return self.api("PUT", f"repos/{self.repo}/contents/{path}", payload)

    def find_open_pr(self, head: str, base: str) -> dict[str, Any] | None:
        owner = self.repo.split("/", 1)[0]
        pulls = self.api("GET", f"repos/{self.repo}/pulls?state=open&head={owner}:{head}&base={base}")
        return pulls[0] if pulls else None

    def create_pr(self, head: str, base: str, title: str, body: str) -> dict[str, Any]:
        return self.api(
            "POST",
            f"repos/{self.repo}/pulls",
            {"head": head, "base": base, "title": title, "body": body},
        )

    def prepare_catalog_pr(
        self,
        *,
        path: str,
        branch: str,
        content: str,
        commit_message: str,
        pr_title: str,
        pr_body: str,
    ) -> dict[str, Any]:
        """Create a branch/file commit and return or create its PR."""
        base = self.default_branch()
        base_sha = self.branch_sha(base)
        if not base_sha:
            raise GitHubError(f"base branch not found: {base}")
        self.ensure_branch(branch, base_sha)
        sha = self.file_sha(path, branch)
        self.put_file(path, branch, content, commit_message, sha)
        existing = self.find_open_pr(branch, base)
        if existing:
            return existing
        return self.create_pr(branch, base, pr_title, pr_body)
