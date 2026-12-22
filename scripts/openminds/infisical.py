"""Infisical OIDC authentication and secret rotation persistence."""

from __future__ import annotations

import json
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Mapping

from .api import HttpResponse, Transport, UrllibTransport
from .balance import SessionState
from .secrets import SecretError, session_to_json


class InfisicalError(RuntimeError):
    """Infisical authentication or secret update failed."""


@dataclass
class GitHubOidcTokenProvider:
    """Fetch a short-lived GitHub OIDC JWT from the runner environment."""

    environ: Mapping[str, str]
    audience: str
    transport: Transport = field(default_factory=UrllibTransport)
    timeout: float = 30.0

    def fetch(self) -> str:
        url = self.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL", "")
        request_token = self.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "")
        if not url or not request_token:
            raise InfisicalError("GitHub OIDC request environment is unavailable")
        separator = "&" if "?" in url else "?"
        request_url = url
        if self.audience:
            request_url += separator + urllib.parse.urlencode({"audience": self.audience})
        response = self.transport.request(
            "GET",
            request_url,
            {"Authorization": f"Bearer {request_token}"},
            None,
            self.timeout,
        )
        if response.status != 200:
            raise InfisicalError(f"GitHub OIDC token request failed: HTTP {response.status}")
        try:
            value = response.json()["value"]
        except (KeyError, TypeError, json.JSONDecodeError) as error:
            raise InfisicalError("GitHub OIDC response is malformed") from error
        if not isinstance(value, str) or not value:
            raise InfisicalError("GitHub OIDC response has no token")
        return value


@dataclass
class InfisicalOidcClient:
    """Exchange GitHub OIDC for an Infisical access token and update secrets."""

    domain: str
    identity_id: str
    organization_slug: str | None = None
    transport: Transport = field(default_factory=UrllibTransport)
    timeout: float = 30.0

    def _request(
        self, method: str, path: str, headers: Mapping[str, str], payload: Mapping[str, Any] | None
    ) -> HttpResponse:
        body = json.dumps(payload).encode() if payload is not None else None
        request_headers = {"Accept": "application/json", **dict(headers)}
        if body is not None:
            request_headers["Content-Type"] = "application/json"
        response = self.transport.request(
            method,
            self.domain.rstrip("/") + path,
            request_headers,
            body,
            self.timeout,
        )
        if response.status >= 400:
            raise InfisicalError(f"Infisical API failed: HTTP {response.status}")
        return response

    def login(self, jwt: str) -> str:
        payload: dict[str, Any] = {"identityId": self.identity_id, "jwt": jwt}
        if self.organization_slug:
            payload["organizationSlug"] = self.organization_slug
        response = self._request("POST", "/api/v1/auth/oidc-auth/login", {}, payload)
        try:
            token = response.json()["accessToken"]
        except (KeyError, TypeError, json.JSONDecodeError) as error:
            raise InfisicalError("Infisical login response is malformed") from error
        if not isinstance(token, str) or not token:
            raise InfisicalError("Infisical login returned no access token")
        return token

    def update_secret(
        self,
        access_token: str,
        *,
        project_id: str,
        environment: str,
        secret_name: str,
        secret_value: str,
        secret_path: str = "/",
    ) -> None:
        name = urllib.parse.quote(secret_name, safe="")
        self._request(
            "PATCH",
            f"/api/v4/secrets/{name}",
            {"Authorization": f"Bearer {access_token}"},
            {
                "projectId": project_id,
                "environment": environment,
                "secretPath": secret_path,
                "secretValue": secret_value,
                "type": "shared",
            },
        )


@dataclass
class InfisicalOidcSecretWriter:
    """Persist rotated provider session values to Infisical via OIDC."""

    token_provider: GitHubOidcTokenProvider
    client: InfisicalOidcClient
    project_id: str
    environment: str
    secret_name: str = "OPENMINDS_PROVIDER_SESSION"
    secret_path: str = "/"

    def write(self, name: str, value: str) -> None:
        """Write one secret; failures are hard errors."""
        if name not in (self.secret_name, "openminds/provider-session"):
            raise SecretError(f"unexpected secret name: {name}")
        jwt = self.token_provider.fetch()
        access = self.client.login(jwt)
        self.client.update_secret(
            access,
            project_id=self.project_id,
            environment=self.environment,
            secret_name=self.secret_name,
            secret_value=value,
            secret_path=self.secret_path,
        )

    def write_session(self, state: SessionState) -> None:
        self.write(self.secret_name, session_to_json(state))
