from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from pageragent import summarize
from pageragent.tools.base import Endpoints, Tool, ToolResult
from pageragent.tools.observability import make_tools

PROM = "http://prom.test:9090"
LOKI = "http://loki.test:3100"
TEMPO = "http://tempo.test:3200"

Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture(autouse=True)
def fake_summaries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(summarize, "summarize_series", lambda points, label="": f"{label} n={len(points)}")
    monkeypatch.setattr(summarize, "log_templates", lambda lines, k=15: f"templates k={k} n={len(lines)}")


def _tools(handler: Handler) -> dict[str, Tool]:
    ep = Endpoints(prometheus=PROM, loki=LOKI, tempo=TEMPO)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return {t.name: t for t in make_tools(ep, client=client)}


def _reply(body: Any, status: int = 200) -> httpx.Response:
    return httpx.Response(
        status, content=json.dumps(body).encode(), headers={"content-type": "application/json"}
    )


def _recorder(body: Any, status: int = 200) -> tuple[list[httpx.Request], Handler]:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return _reply(body, status)

    return seen, handler


def _otlp_span(
    sid: str,
    name: str,
    start_ms: float,
    dur_ms: float,
    parent: str = "",
    code: int | None = None,
    msg: str | None = None,
) -> dict[str, Any]:
    base = 1_800_000_000_000_000_000
    start = base + int(start_ms * 1e6)
    span: dict[str, Any] = {
        "spanId": sid,
        "parentSpanId": parent,
        "name": name,
        "startTimeUnixNano": str(start),
        "endTimeUnixNano": str(start + int(dur_ms * 1e6)),
        "attributes": [],
    }
    if code is not None:
        span["status"] = {"code": code, **({"message": msg} if msg else {})}
    return span


def _trace_body(service: str, spans: list[dict[str, Any]], key: str = "batches") -> dict[str, Any]:
    resource = {"attributes": [{"key": "service.name", "value": {"stringValue": service}}]}
    return {key: [{"resource": resource, "scopeSpans": [{"spans": spans}]}]}


# --- promql_instant -------------------------------------------------------------------------


def test_promql_instant_sorts_by_value_desc() -> None:
    body = {
        "status": "success",
        "data": {
            "resultType": "vector",
            "result": [
                {"metric": {"__name__": "up", "job": "a"}, "value": [1, "1"]},
                {"metric": {"job": "b"}, "value": [1, "3.5"]},
                {"metric": {}, "value": [1, "2"]},
            ],
        },
    }
    seen, handler = _recorder(body)
    res = _tools(handler)["promql_instant"](query="up")
    assert res.ok
    assert res.text == '{job="b"} = 3.5\n{} = 2\n{__name__="up", job="a"} = 1'
    assert seen[0].url.path == "/api/v1/query"


def test_promql_instant_prometheus_error_is_not_ok() -> None:
    _, handler = _recorder({"status": "error", "errorType": "bad_data", "error": "parse error at char 3"})
    res = _tools(handler)["promql_instant"](query="sum(")
    assert not res.ok
    assert "parse error at char 3" in res.text


def test_promql_instant_caps_series_at_40() -> None:
    result = [{"metric": {"i": str(i)}, "value": [1, str(i)]} for i in range(45)]
    _, handler = _recorder({"status": "success", "data": {"resultType": "vector", "result": result}})
    res = _tools(handler)["promql_instant"](query="x")
    lines = res.text.splitlines()
    assert len(lines) == 41
    assert lines[-1] == "... 5 more series omitted (cap 40)"


# --- promql_range ---------------------------------------------------------------------------


def test_promql_range_window_and_summaries() -> None:
    body = {
        "status": "success",
        "data": {
            "resultType": "matrix",
            "result": [
                {
                    "metric": {"__name__": "lat", "service": "orders"},
                    "values": [[1000, "0.1"], [1015, "0.4"]],
                },
            ],
        },
    }
    seen, handler = _recorder(body)
    res = _tools(handler)["promql_range"](query="lat", minutes=15, step_s=15)
    assert res.ok
    assert res.text == '{service="orders"} n=2'
    assert res.raw == body
    params = seen[0].url.params
    assert float(params["end"]) - float(params["start"]) == pytest.approx(900, abs=0.01)
    assert params["step"] == "15"


def test_promql_range_caps_at_20_series() -> None:
    result = [{"metric": {"i": str(i)}, "values": [[1, "1"]]} for i in range(22)]
    _, handler = _recorder({"status": "success", "data": {"resultType": "matrix", "result": result}})
    res = _tools(handler)["promql_range"](query="x")
    assert len(res.text.splitlines()) == 21
    assert "2 more series omitted (cap 20)" in res.text


def test_promql_range_rejects_out_of_bounds_minutes() -> None:
    seen, handler = _recorder({})
    res = _tools(handler)["promql_range"](query="x", minutes=0)
    assert not res.ok
    assert seen == []


# --- alerts_active --------------------------------------------------------------------------


def test_alerts_active_lists_firing_then_pending_only() -> None:
    alerts = [
        {
            "state": "pending",
            "labels": {"alertname": "Slow", "service": "db"},
            "annotations": {"summary": "db is slow"},
            "activeAt": "2026-11-07T01:00:00.123Z",
        },
        {"state": "inactive", "labels": {"alertname": "Quiet"}, "annotations": {}, "activeAt": ""},
        {
            "state": "firing",
            "labels": {"alertname": "Burn", "service": "gateway", "severity": "critical"},
            "annotations": {"summary": "gateway is failing"},
            "activeAt": "2026-11-07T01:44:01.8Z",
        },
    ]
    _, handler = _recorder({"status": "success", "data": {"alerts": alerts}})
    res = _tools(handler)["alerts_active"]()
    assert res.ok
    assert res.text == (
        'firing Burn {service="gateway", severity="critical"} since 2026-11-07T01:44:01'
        " - gateway is failing\n"
        'pending Slow {service="db"} since 2026-11-07T01:00:00 - db is slow'
    )


# --- logs_search ----------------------------------------------------------------------------


def test_logs_search_escapes_quotes_and_backslashes() -> None:
    seen, handler = _recorder({"status": "success", "data": {"resultType": "streams", "result": []}})
    res = _tools(handler)["logs_search"](service="orders", contains='say "hi" \\ now')
    assert res.ok
    assert res.text == "no log lines for service=orders in last 10 min"
    assert seen[0].url.params["query"] == '{service_name="orders"} |= "say \\"hi\\" \\\\ now"'
    assert seen[0].url.params["direction"] == "backward"
    assert seen[0].url.params["limit"] == "500"


def test_logs_search_level_filter_precedes_line_filter() -> None:
    seen, handler = _recorder({"status": "success", "data": {"resultType": "streams", "result": []}})
    _tools(handler)["logs_search"](service="orders", level="ERROR", contains="timeout")
    assert seen[0].url.params["query"] == '{service_name="orders"} | detected_level=~"(?i)ERROR" |= "timeout"'


def test_logs_search_rejects_bad_service_and_level_without_request() -> None:
    seen, handler = _recorder({})
    tools = _tools(handler)
    bad_service = tools["logs_search"](service='orders"} or {x="y')
    bad_level = tools["logs_search"](service="orders", level="TRACE")
    assert not bad_service.ok
    assert "invalid service" in bad_service.text
    assert not bad_level.ok
    assert seen == []


def test_logs_search_summarizes_and_lists_recent_lines_with_trace_ids() -> None:
    long_line = "x" * 400
    body = {
        "status": "success",
        "data": {
            "resultType": "streams",
            "result": [
                {
                    "stream": {"detected_level": "ERROR", "trace_id": "abc123", "service_name": "orders"},
                    "values": [["1794015879000000002", "payment declined"]],
                },
                {
                    "stream": {"detected_level": "INFO", "service_name": "orders"},
                    "values": [["1794015879000000003", long_line], ["1794015879000000001", "order placed"]],
                },
            ],
        },
    }
    _, handler = _recorder(body)
    res = _tools(handler)["logs_search"](service="orders")
    assert res.ok
    lines = res.text.splitlines()
    assert lines[0] == "3 lines in last 10 min"
    assert lines[1] == "templates k=15 n=3"
    assert lines[2] == "recent: INFO " + "x" * 300
    assert lines[3] == "recent: ERROR trace_id=abc123 payment declined"
    assert lines[4] == "recent: INFO order placed"
    assert len(lines) == 5


def test_logs_search_backend_error_is_not_ok() -> None:
    _, handler = _recorder({"message": "parse error"}, status=500)
    res = _tools(handler)["logs_search"](service="orders")
    assert not res.ok
    assert "HTTP 500" in res.text


# --- traces_search --------------------------------------------------------------------------


def test_traces_search_builds_traceql() -> None:
    seen, handler = _recorder({"traces": []})
    tools = _tools(handler)
    tools["traces_search"](service="orders", min_duration_ms=500, status_error=True)
    assert seen[-1].url.params["q"] == '{resource.service.name="orders" && duration>500ms && status=error}'
    tools["traces_search"]()
    assert seen[-1].url.params["q"] == "{}"


def test_traces_search_formats_one_line_per_trace() -> None:
    body = {
        "traces": [
            {
                "traceID": "0123456789abcdef",
                "rootServiceName": "gateway",
                "rootTraceName": "GET /checkout",
                "durationMs": 812,
            },
        ]
    }
    _, handler = _recorder(body)
    res = _tools(handler)["traces_search"](service="gateway")
    assert res.ok
    assert (
        res.text.splitlines()[1] == "trace=0123456789abcdef service=gateway name=GET /checkout duration=812ms"
    )


# --- trace_get ------------------------------------------------------------------------------


def test_trace_get_orders_children_by_start_time() -> None:
    spans = [
        _otlp_span("b", "charge", 30, 20, parent="r"),
        _otlp_span("a1", "INSERT orders", 12, 30, parent="a"),
        _otlp_span("a", "POST /orders", 10, 40, parent="r"),
        _otlp_span("r", "GET /checkout", 0, 100),
    ]
    _, handler = _recorder(_trace_body("gateway", spans))
    res = _tools(handler)["trace_get"](trace_id="0123456789abcdef0123456789abcdef")
    assert res.ok
    tree = res.text.splitlines()
    assert tree[0].startswith("trace 0123456789abcdef0123456789abcdef: 4 spans, services: gateway")
    assert tree[1:5] == [
        "gateway GET /checkout 100.0ms unset",
        "  gateway POST /orders 40.0ms unset",
        "    gateway INSERT orders 30.0ms unset",
        "  gateway charge 20.0ms unset",
    ]


def test_trace_get_reads_resourceSpans_key_and_lists_slowest_self_time() -> None:
    spans = [
        _otlp_span("r", "GET /checkout", 0, 100),
        _otlp_span("a", "POST /orders", 10, 40, parent="r"),
        _otlp_span("a1", "INSERT orders", 12, 30, parent="a"),
        _otlp_span("b", "charge", 30, 20, parent="r"),
    ]
    body = _trace_body("gateway", spans, key="resourceSpans")
    _, handler = _recorder(body)
    res = _tools(handler)["trace_get"](trace_id="abcdef0123456789")
    assert res.ok
    tail = res.text.splitlines()
    idx = tail.index("slowest by self-time (top 5):")
    assert tail[idx + 1] == "  gateway GET /checkout self=40.0ms total=100.0ms"
    assert tail[idx + 2] == "  gateway INSERT orders self=30.0ms total=30.0ms"


def test_trace_get_caps_tree_at_60_spans() -> None:
    spans = [_otlp_span("r", "root", 0, 1000)]
    spans += [_otlp_span(f"c{i}", f"child {i}", 1 + i, 1, parent="r") for i in range(69)]
    _, handler = _recorder(_trace_body("orders", spans))
    res = _tools(handler)["trace_get"](trace_id="abcdef0123456789")
    assert "... 10 more spans omitted (cap 60)" in res.text.splitlines()


def test_trace_get_shows_error_status_and_message() -> None:
    spans = [_otlp_span("r", "POST /orders", 0, 5, code=2, msg="boom: card declined")]
    _, handler = _recorder(_trace_body("orders", spans))
    res = _tools(handler)["trace_get"](trace_id="abcdef0123456789")
    assert 'orders POST /orders 5.0ms error msg="boom: card declined"' in res.text


@pytest.mark.parametrize("bad", ["../etc/passwd", "XYZ", "abc", "0123456789abcdef0123456789abcdef0"])
def test_trace_get_rejects_invalid_id_without_request(bad: str) -> None:
    seen, handler = _recorder({})
    res: ToolResult = _tools(handler)["trace_get"](trace_id=bad)
    assert not res.ok
    assert seen == []


def _metrics_handler(names: list[str], meta: dict[str, Any]) -> tuple[list[httpx.Request], Handler]:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.path.endswith("/metadata"):
            return _reply({"status": "success", "data": meta})
        return _reply({"status": "success", "data": names})

    return seen, handler


def test_metrics_list_puts_recording_rules_first_with_help() -> None:
    names = ["http_server_requests_total", "go_goroutines", "service:http_error_ratio:rate30s"]
    meta = {"http_server_requests": [{"type": "counter", "help": "Requests served"}]}
    _, handler = _metrics_handler(names, meta)
    res = _tools(handler)["metrics_list"]()
    lines = res.text.splitlines()
    assert res.ok and lines[0].startswith("3 metrics")
    assert lines[1].startswith("service:http_error_ratio:rate30s [recording rule]")
    assert "http_server_requests_total [counter] Requests served" in res.text


def test_metrics_list_filters_by_substring_and_service() -> None:
    seen, handler = _metrics_handler(["http_server_requests_total", "go_goroutines"], {})
    res = _tools(handler)["metrics_list"](contains="HTTP", service="orders")
    assert "go_goroutines" not in res.text and "http_server_requests_total" in res.text
    assert seen[0].url.params["match[]"] == '{service="orders"}'


def test_metrics_list_rejects_bad_service_and_reports_empty() -> None:
    _, handler = _metrics_handler([], {})
    tools = _tools(handler)
    assert not tools["metrics_list"](service='x"}').ok
    assert tools["metrics_list"](contains="nope").text == "no metrics containing 'nope'"
