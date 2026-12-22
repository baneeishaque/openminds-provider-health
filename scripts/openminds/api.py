"""Timeout-bounded HTTP primitives with secret-safe diagnostics."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol

from .redaction import redact, redact_headers


@dataclass(frozen=True)
class HttpResponse:
    """One HTTP response with redacted diagnostics."""

    status: int
    headers: Mapping[str, str]
    body: bytes
    url: str

    def json(self) -> Any:
        """Decode the body as JSON."""
        return json.loads(self.body.decode("utf-8"))

    def diagnostic(self) -> dict[str, Any]:
        """Return a redacted, bounded diagnostic object."""
        text = self.body.decode("utf-8", errors="replace")[:800]
        return {
            "status": self.status,
            "url": self.url,
            "headers": redact_headers(dict(self.headers)),
            "body": redact(text),
        }


class Transport(Protocol):
    """Injectable transport used by tests."""

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> HttpResponse:
        """Perform one request."""


@dataclass
class UrllibTransport:
    """Standard-library transport; every call carries a timeout."""

    timeout: float = 30.0

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> HttpResponse:
        request = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return HttpResponse(
                    status=response.status,
                    headers=dict(response.headers.items()),
                    body=response.read(),
                    url=response.url,
                )
        except urllib.error.HTTPError as error:
            return HttpResponse(
                status=error.code,
                headers=dict(error.headers.items()) if error.headers else {},
                body=error.read(),
                url=url,
            )


@dataclass
class JsonApi:
    """Small JSON client pinned to one base URL."""

    base_url: str
    transport: Transport = field(default_factory=UrllibTransport)
    timeout: float = 30.0

    def request(
        self,
        method: str,
        path: str,
        *,
        headers: Mapping[str, str] | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> HttpResponse:
        url = self.base_url.rstrip("/") + "/" + path.lstrip("/")
        request_headers = {"Accept": "application/json", **dict(headers or {})}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode()
            request_headers["Content-Type"] = "application/json"
        return self.transport.request(method, url, request_headers, body, self.timeout)

    def get(self, path: str, **kwargs: Any) -> HttpResponse:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> HttpResponse:
        return self.request("POST", path, **kwargs)


def redact_url(url: str) -> str:
    """Remove userinfo and query values from a URL before logging."""
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ""
    if parsed.port:
        host += f":{parsed.port}"
    return urllib.parse.urlunsplit((parsed.scheme, host, parsed.path, "", ""))
