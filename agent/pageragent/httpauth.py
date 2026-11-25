"""Headers that go to one origin and path only.

Pager's tools share one HTTP client. A Grafana token must reach Grafana's data
source proxy and nothing else, and a tenant header (X-Scope-OrgID) only the
store it names: not a code host, not another store, not a redirect target (the
client does not follow redirects).
"""

from __future__ import annotations

from collections.abc import Generator
from urllib.parse import urlsplit

import httpx


class _Scope:
    def __init__(self, base: str, headers: dict[str, str]) -> None:
        u = urlsplit(base)
        self.scheme, self.host, self.port = u.scheme, u.hostname, u.port
        self.prefix = u.path.rstrip("/") + "/"
        self.headers = headers

    def applies(self, url: httpx.URL) -> bool:
        return (
            url.scheme == self.scheme
            and url.host == self.host
            and url.port == self.port
            and (url.path + "/").startswith(self.prefix)
        )


class ScopedHeaders(httpx.Auth):
    """Add each rule's headers only to requests under that rule's base URL."""

    def __init__(self, rules: list[tuple[str, dict[str, str]]]) -> None:
        self.scopes = [_Scope(base, headers) for base, headers in rules]

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        for scope in self.scopes:
            if scope.applies(request.url):
                request.headers.update(scope.headers)
        yield request
