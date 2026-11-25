"""Credentials that go to one origin and path only.

Pager's tools share one HTTP client. A Grafana token must reach Grafana's data
source proxy and nothing else: not a code host, not Elasticsearch, not a
redirect target (the client does not follow redirects).
"""

from __future__ import annotations

from collections.abc import Generator
from urllib.parse import urlsplit

import httpx


class ScopedBearer(httpx.Auth):
    """Add `Authorization: Bearer <token>` only to requests under `base`."""

    def __init__(self, base: str, token: str) -> None:
        u = urlsplit(base)
        self.scheme, self.host, self.port = u.scheme, u.hostname, u.port
        self.prefix = u.path.rstrip("/") + "/"
        self.token = token

    def applies(self, url: httpx.URL) -> bool:
        return (
            url.scheme == self.scheme
            and url.host == self.host
            and url.port == self.port
            and (url.path + "/").startswith(self.prefix)
        )

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        if self.applies(request.url):
            request.headers["Authorization"] = f"Bearer {self.token}"
        yield request
