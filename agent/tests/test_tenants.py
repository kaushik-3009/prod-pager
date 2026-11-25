"""Multi-tenant stores (Mimir, Cortex, Loki, Tempo): X-Scope-OrgID, scoped per store (E36)."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from pageragent import service
from pageragent.config import ConfigError, parse


def test_each_tenant_header_goes_only_to_its_own_store() -> None:
    cfg = parse(
        {
            "sources": {
                "grafana": {"url": "https://grafana.example", "token_env": "G"},
                "prometheus": {"url": "http://mimir:9009/prometheus", "tenant": "team-a"},
                "loki": {"url": "http://loki:3100", "tenant": "team-a|team-b"},
                "tempo": {"grafana_datasource": "tempo-uid"},
            }
        },
        env={"G": "glsa"},
    )
    auth = cfg.sources.auth()
    assert auth is not None
    seen: dict[str, dict[str, str]] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen[str(req.url)] = {k: v for k, v in req.headers.items() if k in ("x-scope-orgid", "authorization")}
        return httpx.Response(200, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler), auth=auth)
    expected = {
        "http://mimir:9009/prometheus/api/v1/query": {"x-scope-orgid": "team-a"},
        "http://mimir:9009/api/v1/push": {},  # outside the configured path
        "http://loki:3100/loki/api/v1/query_range": {"x-scope-orgid": "team-a|team-b"},
        "https://grafana.example/api/datasources/proxy/uid/tempo-uid/api/search": {
            "authorization": "Bearer glsa"
        },
        "https://gitlab.com/api/v4/projects": {},
    }
    for url in expected:
        client.get(url)
    assert seen == expected


@pytest.mark.parametrize(
    ("sources", "match"),
    [
        ({"prometheus": {"url": "http://m", "tenant": "a b"}}, "tenant id"),
        ({"loki": {"url": "http://l", "tenant": ""}}, "tenant id"),
        ({"tempo": {"url": "http://t", "tenant": 7}}, "tenant id"),
        (
            {
                "grafana": {"url": "https://g", "token_env": "G"},
                "prometheus": {"grafana_datasource": "p", "tenant": "a"},
            },
            "in Grafana's data source",
        ),
    ],
)
def test_bad_tenants_are_refused(sources: dict[str, Any], match: str) -> None:
    with pytest.raises(ConfigError, match=match):
        parse({"sources": sources}, env={"G": "t"})


def test_check_runs_a_real_query_so_a_missing_tenant_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(url: str, **kw: Any) -> httpx.Response:
        assert url.endswith("/api/v1/query") and kw["params"] == {"query": "vector(1)"}
        if kw.get("auth") is not None:  # the tenant header rides on the scoped auth
            return httpx.Response(200, json={"status": "success"})
        return httpx.Response(401, text="no org id\n")

    monkeypatch.setattr(service.httpx, "get", fake_get)
    without = parse({"sources": {"prometheus": {"url": "http://mimir:9009/prometheus"}}}, env={})
    assert service.check(without) == [("prometheus", False, "query API returned HTTP 401: no org id")]
    with_tenant = parse(
        {"sources": {"prometheus": {"url": "http://mimir:9009/prometheus", "tenant": "team-a"}}}, env={}
    )
    assert service.check(with_tenant) == [("prometheus", True, "query API answered")]


def test_check_shows_a_failing_sources_own_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        service.httpx,
        "get",
        lambda url, **kw: httpx.Response(503, text="Ingester not ready: waiting for 15s after being ready\n"),
    )
    cfg = parse({"sources": {"loki": {"url": "http://loki:3100"}}}, env={})
    assert service.check(cfg) == [
        ("loki", False, "HTTP 503: Ingester not ready: waiting for 15s after being ready")
    ]
