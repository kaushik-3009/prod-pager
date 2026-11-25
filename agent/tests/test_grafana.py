"""Prometheus, Loki and Tempo through Grafana's data source proxy (E35)."""

from __future__ import annotations

import httpx
import pytest

from pageragent.config import ConfigError, parse
from pageragent.httpauth import ScopedHeaders

GRAFANA = {"url": "https://grafana.example:3000/", "token_env": "G"}


def test_sources_become_proxy_urls_on_one_grafana() -> None:
    cfg = parse(
        {
            "sources": {
                "grafana": GRAFANA,
                "prometheus": {"grafana_datasource": "prom-main"},
                "loki": {"grafana_datasource": "loki_1"},
                "tempo": {"url": "http://tempo:3200"},  # mixing is fine
            }
        },
        env={"G": "glsa_x"},
    )
    s = cfg.sources
    assert s.prometheus is not None and s.loki is not None and s.tempo is not None
    assert s.prometheus.url == "https://grafana.example:3000/api/datasources/proxy/uid/prom-main"
    assert s.loki.url == "https://grafana.example:3000/api/datasources/proxy/uid/loki_1"
    assert s.tempo.url == "http://tempo:3200"


@pytest.mark.parametrize(
    ("sources", "match"),
    [
        ({"prometheus": {"grafana_datasource": "p"}}, r"needs a \[sources.grafana\]"),
        ({"grafana": GRAFANA, "prometheus": {"grafana_datasource": "p", "url": "http://p"}}, "not both"),
        ({"grafana": GRAFANA, "prometheus": {"grafana_datasource": "../admin"}}, "uid"),
        ({"grafana": {"url": "https://g"}}, "token_env"),
    ],
)
def test_bad_grafana_configs_are_refused(sources: dict[str, object], match: str) -> None:
    with pytest.raises(ConfigError, match=match):
        parse({"sources": sources}, env={"G": "t"})


def test_the_token_goes_to_grafanas_proxy_path_only() -> None:
    cfg = parse(
        {"sources": {"grafana": GRAFANA, "prometheus": {"grafana_datasource": "p"}}}, env={"G": "glsa_x"}
    )
    auth = cfg.sources.auth()
    assert isinstance(auth, ScopedHeaders)
    seen: dict[str, str | None] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen[str(req.url)] = req.headers.get("Authorization")
        return httpx.Response(200, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler), auth=auth)
    urls = {
        "https://grafana.example:3000/api/datasources/proxy/uid/p/api/v1/query": "Bearer glsa_x",
        "https://grafana.example:3000/api/datasources/proxy": "Bearer glsa_x",
        "https://grafana.example:3000/api/datasources/proxyevil/x": None,  # prefix look-alike
        "https://grafana.example:3000/api/serviceaccounts": None,  # Grafana, but not the proxy
        "https://grafana.example:3001/api/datasources/proxy/uid/p": None,  # other port
        "http://grafana.example:3000/api/datasources/proxy/uid/p": None,  # plain http
        "https://grafana.example.evil.com:3000/api/datasources/proxy/uid/p": None,
        "https://api.github.com/repos/a/b/commits": None,
    }
    for url in urls:
        client.get(url)
    assert seen == urls
    assert parse({}, env={}).sources.auth() is None
