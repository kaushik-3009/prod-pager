"""Elasticsearch/OpenSearch, VictoriaLogs, Jaeger and Zipkin behind logs_search and the trace tools.

Fixtures are responses captured from the real servers (OpenSearch 2.18, VictoriaLogs 1.54,
Jaeger 2.1, Zipkin 3.4).
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from pageragent import prompts
from pageragent.config import ConfigError, parse
from pageragent.registry import build_tools_for
from pageragent.tools import backends

FIX = Path(__file__).parent / "fixtures" / "backends"
TRACE = "4bf92f3577b34da6a3ce929d0e0e4736"


def client(routes: dict[str, Any], seen: list[httpx.Request]) -> httpx.Client:
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        for prefix, body in routes.items():
            if req.url.path.startswith(prefix):
                if isinstance(body, int):
                    return httpx.Response(body, text="not found")
                return httpx.Response(200, content=(FIX / body).read_bytes())
        return httpx.Response(404, text="no route")

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_es_query_matches_keyword_copies_and_tolerates_missing_fields() -> None:
    seen: list[httpx.Request] = []
    http = client({"/logs-shop/_search": "opensearch-search.json"}, seen)
    fields = backends.ElasticFields(index="logs-shop")
    res = backends.es_logs_search(
        http, "http://es", fields, {"Authorization": "ApiKey k"}, "payments-api", level="WARN"
    )
    assert res.ok and "db pool exhausted (<n>/<n> in use)" in res.text
    body = json.loads(seen[0].content)
    filters = body["query"]["bool"]["filter"]
    assert filters[0] == {"range": {"@timestamp": {"gte": "now-10m"}}}
    service_terms = filters[1]["bool"]["should"]
    assert {"term": {"service.name.keyword": "payments-api"}} in service_terms
    levels = {next(iter(t["term"].values())) for t in filters[2]["bool"]["should"]}
    assert levels == {"WARN", "warn", "Warn"}
    assert body["sort"][0]["@timestamp"]["unmapped_type"] == "date"
    assert seen[0].headers["Authorization"] == "ApiKey k"


def test_es_contains_is_a_phrase_and_bad_input_is_refused() -> None:
    seen: list[httpx.Request] = []
    http = client({"/logs-*/_search": "opensearch-search.json"}, seen)
    backends.es_logs_search(
        http, "http://es", backends.ElasticFields(), {}, "orders", contains="connection refused"
    )
    assert {"match_phrase": {"message": "connection refused"}} in json.loads(seen[0].content)["query"][
        "bool"
    ]["filter"]
    with pytest.raises(Exception, match="level"):
        backends.es_logs_search(http, "http://es", backends.ElasticFields(), {}, "orders", level="FATAL")


def test_jaeger_search_and_trace_show_the_failing_span() -> None:
    seen: list[httpx.Request] = []
    http = client({"/api/traces/": "jaeger-trace.json", "/api/traces": "jaeger-search.json"}, seen)
    found = backends.jaeger_traces_search(http, "http://j", service="payments-api", status_error=True)
    assert f"trace={TRACE} service=gateway name=GET /checkout duration=2120ms spans=3 errors=1" in found.text
    assert json.loads(seen[0].url.params["tags"]) == {"error": "true"}
    tree = backends.jaeger_trace_get(http, "http://j", TRACE).text
    assert '    payments-api POST /charge 2005.0ms error msg="db pool exhausted"' in tree
    with pytest.raises(Exception, match="needs a service"):
        backends.jaeger_traces_search(http, "http://j")


def test_zipkin_search_trace_and_missing_trace() -> None:
    seen: list[httpx.Request] = []
    http = client(
        {
            "/api/v2/traces": "zipkin-search.json",
            f"/api/v2/trace/{TRACE}": "zipkin-trace.json",
            "/api/v2/trace/": 404,
        },
        seen,
    )
    found = backends.zipkin_traces_search(http, "http://z", min_duration_ms=1000)
    assert "spans=3 errors=1" in found.text and seen[0].url.params["minDuration"] == "1000000"
    assert (
        'payments-api post /charge 2005.0ms error msg="db pool exhausted"'
        in backends.zipkin_trace_get(http, "http://z", TRACE).text
    )
    assert backends.zipkin_trace_get(http, "http://z", "0" * 32).text.endswith("no spans")


def test_config_one_store_per_kind_and_validated_fields() -> None:
    with pytest.raises(ConfigError, match="one trace store"):
        parse({"sources": {"tempo": {"url": "http://t"}, "jaeger": {"url": "http://j"}}}, env={})
    with pytest.raises(ConfigError, match="one log store"):
        parse({"sources": {"loki": {"url": "http://l"}, "elasticsearch": {"url": "http://e"}}}, env={})
    with pytest.raises(ConfigError, match="field name"):
        parse({"sources": {"elasticsearch": {"url": "http://e", "service_field": 'x"}'}}}, env={})
    with pytest.raises(ConfigError, match="index"):
        parse({"sources": {"elasticsearch": {"url": "http://e", "index": "logs/_delete"}}}, env={})


def test_elasticsearch_auth_comes_from_env() -> None:
    basic = parse(
        {"sources": {"elasticsearch": {"url": "http://e", "username": "ro", "password_env": "P"}}},
        env={"P": "pw"},
    )
    assert basic.sources.elasticsearch is not None
    assert basic.sources.elasticsearch.headers() == {
        "Authorization": "Basic " + base64.b64encode(b"ro:pw").decode()
    }
    key = parse({"sources": {"elasticsearch": {"url": "http://e", "api_key_env": "K"}}}, env={"K": "abc"})
    assert key.sources.elasticsearch is not None and key.sources.elasticsearch.headers() == {
        "Authorization": "ApiKey abc"
    }


def test_tools_and_prompt_name_the_configured_stores() -> None:
    cfg = parse({"sources": {"elasticsearch": {"url": "http://e"}, "zipkin": {"url": "http://z"}}}, env={})
    tools = {t.name: t for t in build_tools_for(cfg)}
    assert set(tools) == {"logs_search", "traces_search", "trace_get"}
    assert tools["logs_search"].description.startswith("Search Elasticsearch/OpenSearch logs")
    assert tools["trace_get"].description.startswith("Fetch one Zipkin trace")
    assert "logs (Elasticsearch/OpenSearch), traces (Zipkin)" in prompts.system_prompt(cfg)


# ---- VictoriaLogs --------------------------------------------------------------------


def vl_client(seen: list[httpx.Request], status: int = 200) -> httpx.Client:
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if status != 200:
            return httpx.Response(status, content=(FIX / "victorialogs-bad-query.txt").read_bytes())
        query = dict(httpx.QueryParams(req.content.decode()))["query"]
        name = "victorialogs-count.ndjson" if "stats count()" in query else "victorialogs-lines.ndjson"
        return httpx.Response(200, content=(FIX / name).read_bytes())

    return httpx.Client(transport=httpx.MockTransport(handler))


def sent_queries(seen: list[httpx.Request]) -> list[str]:
    return [dict(httpx.QueryParams(r.content.decode()))["query"] for r in seen]


def test_victorialogs_query_is_exact_on_service_and_any_case_on_level() -> None:
    seen: list[httpx.Request] = []
    res = backends.vl_logs_search(
        vl_client(seen),
        "http://vl",
        backends.VictoriaFields(),
        {"AccountID": "7"},
        "payments-api",
        level="ERROR",
        minutes=60,
        limit=6,
    )
    count_q, lines_q = sent_queries(seen)
    where = '_time:60m "service.name":="payments-api" "level":in("ERROR", "Error", "error")'
    assert count_q == where + " | stats count() n"
    assert lines_q == where + " | sort by (_time desc) | limit 6"
    assert all(r.url.path == "/select/logsql/query" and r.method == "POST" for r in seen)
    assert seen[0].headers["AccountID"] == "7"
    assert res.ok and res.text.startswith("12 lines in last 60 min (showing 6); narrow the search")
    assert '1x config key "<s>" set to <n>' in res.text  # template over all lines
    assert res.text.split("\n")[4] == "recent: info charge 14 ok"  # newest first


def test_victorialogs_phrases_are_escaped_and_bad_input_is_refused() -> None:
    seen: list[httpx.Request] = []
    backends.vl_logs_search(
        vl_client(seen),
        "http://vl",
        backends.VictoriaFields("svc", "severity"),
        {},
        "checkout",
        contains='key "a\\b" | delete',
    )
    assert (
        sent_queries(seen)[0] == '_time:10m "svc":="checkout" "key \\"a\\\\b\\" | delete" | stats count() n'
    )
    with pytest.raises(backends.ToolError, match="invalid service"):
        backends.vl_logs_search(vl_client([]), "http://vl", backends.VictoriaFields(), {}, 'x" or *')


def test_victorialogs_errors_reach_the_model_as_text() -> None:
    with pytest.raises(backends.ToolError, match=r"HTTP 400 .*cannot parse"):
        backends.vl_logs_search(
            vl_client([], status=400), "http://vl", backends.VictoriaFields(), {}, "checkout"
        )


def test_victorialogs_config_auth_tenant_and_prompt() -> None:
    cfg = parse(
        {
            "sources": {
                "victorialogs": {"url": "http://vl", "token_env": "T", "account_id": 3, "project_id": 0}
            }
        },
        env={"T": "tok"},
    )
    vl = cfg.sources.victorialogs
    assert vl is not None and vl.headers() == {
        "Authorization": "Bearer tok",
        "AccountID": "3",
        "ProjectID": "0",
    }
    basic = parse(
        {"sources": {"victorialogs": {"url": "http://vl", "username": "ro", "password_env": "P"}}},
        env={"P": "pw"},
    ).sources.victorialogs
    assert basic is not None and basic.headers() == {
        "Authorization": "Basic " + base64.b64encode(b"ro:pw").decode()
    }
    with pytest.raises(ConfigError, match="one log store"):
        parse({"sources": {"loki": {"url": "http://l"}, "victorialogs": {"url": "http://v"}}}, env={})
    with pytest.raises(ConfigError, match="non-negative integer"):
        parse({"sources": {"victorialogs": {"url": "http://v", "account_id": "7"}}}, env={})
    with pytest.raises(ConfigError, match="field name"):
        parse({"sources": {"victorialogs": {"url": "http://v", "level_field": "a b"}}}, env={})
    tools = {t.name: t for t in build_tools_for(cfg)}
    assert tools["logs_search"].description.startswith("Search VictoriaLogs logs")
    assert "logs (VictoriaLogs)" in prompts.system_prompt(cfg)
