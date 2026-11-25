"""Read-only observability tools over Prometheus, Loki and Tempo (DESIGN I1, §7)."""

from __future__ import annotations

import math
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from functools import partial
from typing import Any

import httpx

from pageragent import summarize
from pageragent.tools.base import (
    HTTP_TIMEOUT_S,
    Endpoints,
    Tool,
    ToolError,
    ToolResult,
    check_service,
    get_json,
    prometheus,
)

SERIES_CAP = 40
RANGE_SERIES_CAP = 20
ALERT_CAP = 50
LOG_TEMPLATE_K = 15
LOG_RECENT = 5
RECENT_CHARS = 300
TRACE_LIMIT_MAX = 100
SPAN_CAP = 60
SLOWEST = 5
MSG_CHARS = 120
LEVELS = ("DEBUG", "INFO", "WARN", "ERROR")
_TRACE_ID_RE = re.compile(r"[0-9a-f]{16,32}")


def _check_range(name: str, value: int, lo: int, hi: int) -> int:
    if not lo <= value <= hi:
        raise ToolError(f"{name} must be between {lo} and {hi}, got {value}")
    return int(value)


def _labels(metric: dict[str, str], drop: Iterable[str] = ()) -> str:
    skip = set(drop)
    items = [f'{k}="{v}"' for k, v in sorted(metric.items()) if k not in skip]
    return "{" + ", ".join(items) + "}"


def _sort_value(v: str) -> float:
    f = float(v)
    return -math.inf if math.isnan(f) else f


def _escape_logql(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _clip(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 3] + "..."


def _attr_map(attrs: list[dict[str, Any]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for a in attrs:
        value = a.get("value") or {}
        if isinstance(value, dict) and value:
            out[str(a.get("key", ""))] = str(next(iter(value.values())))
    return out


def _status_name(code: Any) -> str:
    if code in (2, "2", "STATUS_CODE_ERROR"):
        return "error"
    if code in (1, "1", "STATUS_CODE_OK"):
        return "ok"
    return "unset"


@dataclass
class _Span:
    span_id: str
    parent_id: str
    service: str
    name: str
    start_ns: int
    duration_ms: float
    status: str
    message: str
    self_ms: float = 0.0


def _flatten_spans(body: Any) -> list[_Span]:
    if not isinstance(body, dict):
        return []
    trace = body.get("trace") or {}
    resource_spans = body.get("batches") or body.get("resourceSpans") or trace.get("resourceSpans") or []
    spans: list[_Span] = []
    for rs in resource_spans:
        res_attrs = _attr_map((rs.get("resource") or {}).get("attributes") or [])
        service = res_attrs.get("service.name", "?")
        scopes = rs.get("scopeSpans") or rs.get("instrumentationLibrarySpans") or []
        for scope in scopes:
            for sp in scope.get("spans") or []:
                start = int(sp.get("startTimeUnixNano") or 0)
                end = int(sp.get("endTimeUnixNano") or start)
                status = sp.get("status") or {}
                attrs = _attr_map(sp.get("attributes") or [])
                message = (
                    status.get("message")
                    or attrs.get("exception.message")
                    or attrs.get("error.message")
                    or ""
                )
                spans.append(
                    _Span(
                        span_id=str(sp.get("spanId", "")),
                        parent_id=str(sp.get("parentSpanId") or ""),
                        service=service,
                        name=str(sp.get("name", "?")),
                        start_ns=start,
                        duration_ms=max(0.0, (end - start) / 1e6),
                        status=_status_name(status.get("code")),
                        message=str(message),
                    )
                )
    return spans


def _norm_trace_id(tid: str) -> str:
    """Tempo search drops leading zeros of 128-bit ids; 64-bit (16-char) ids stay as they are."""
    return tid.zfill(32) if 16 < len(tid) < 32 else tid


def _render_trace(trace_id: str, spans: list[_Span]) -> str:
    by_id = {s.span_id: s for s in spans}
    children: dict[str, list[_Span]] = {}
    roots: list[_Span] = []
    for s in spans:
        if s.parent_id and s.parent_id in by_id and s.parent_id != s.span_id:
            children.setdefault(s.parent_id, []).append(s)
        else:
            roots.append(s)
    for kids in children.values():
        kids.sort(key=lambda s: s.start_ns)
    roots.sort(key=lambda s: s.start_ns)

    for s in spans:
        child_total = sum(c.duration_ms for c in children.get(s.span_id, []))
        s.self_ms = max(0.0, s.duration_ms - child_total)

    ordered: list[tuple[int, _Span]] = []
    seen: set[str] = set()

    def walk(span: _Span, depth: int) -> None:
        if span.span_id and span.span_id in seen:
            return
        seen.add(span.span_id)
        ordered.append((depth, span))
        for kid in children.get(span.span_id, []):
            walk(kid, depth + 1)

    for root in roots:
        walk(root, 0)

    services = ", ".join(sorted({s.service for s in spans}))
    lines = [f"trace {trace_id}: {len(spans)} spans, services: {services}"]
    for depth, s in ordered[:SPAN_CAP]:
        line = f"{'  ' * depth}{s.service} {s.name} {s.duration_ms:.1f}ms {s.status}"
        if s.message:
            line += f' msg="{_clip(s.message, MSG_CHARS)}"'
        lines.append(line)
    omitted = len(ordered) - SPAN_CAP
    if omitted > 0:
        lines.append(f"... {omitted} more spans omitted (cap {SPAN_CAP})")
    lines.append(f"slowest by self-time (top {SLOWEST}):")
    for s in sorted(spans, key=lambda s: s.self_ms, reverse=True)[:SLOWEST]:
        lines.append(f"  {s.service} {s.name} self={s.self_ms:.1f}ms total={s.duration_ms:.1f}ms")
    return "\n".join(lines)


def promql_instant(http: httpx.Client, base: str, query: str, time: float | None = None) -> ToolResult:
    if not query.strip():
        raise ToolError("query is empty")
    params = {"query": query}
    if time is not None:
        params["time"] = repr(float(time))
    body = prometheus(http, base, "/api/v1/query", params)
    data = body["data"]
    rtype = data.get("resultType")
    if rtype in ("scalar", "string"):
        return ToolResult(text=f"{rtype} = {data['result'][1]}", raw=body)
    rows = sorted(data.get("result", []), key=lambda r: _sort_value(r["value"][1]), reverse=True)
    if not rows:
        return ToolResult(text="no series", raw=body)
    lines = [f"{_labels(r['metric'])} = {r['value'][1]}" for r in rows[:SERIES_CAP]]
    if len(rows) > SERIES_CAP:
        lines.append(f"... {len(rows) - SERIES_CAP} more series omitted (cap {SERIES_CAP})")
    return ToolResult(text="\n".join(lines), raw=body)


METRIC_CAP = 60
HELP_CHARS = 90


def metrics_list(
    http: httpx.Client, base: str, contains: str | None = None, service: str | None = None
) -> ToolResult:
    """Metric names Prometheus holds now, recording rules first, with type and help."""
    params: dict[str, str] = {}
    if service is not None:
        params["match[]"] = f'{{service="{check_service(service)}"}}'
    body = prometheus(http, base, "/api/v1/label/__name__/values", params)
    names = [str(n) for n in body.get("data") or []]
    if contains:
        needle = contains.lower()
        names = [n for n in names if needle in n.lower()]
    scope = f" for service={service}" if service else ""
    scope += f" containing {contains!r}" if contains else ""
    if not names:
        return ToolResult(text=f"no metrics{scope}", raw=body)
    try:
        meta = prometheus(http, base, "/api/v1/metadata", {}).get("data") or {}
    except ToolError:
        meta = {}  # names alone are still useful
    # Recording rules (name:with:colons) are pre-aggregated per service; list them first.
    names.sort(key=lambda n: (":" not in n, n))
    lines = [f"{len(names)} metrics{scope} (recording rules first):"]
    for name in names[:METRIC_CAP]:
        base_name = re.sub(r"_(bucket|count|sum|total)$", "", name)
        info = (meta.get(name) or meta.get(base_name) or [{}])[0]
        kind = info.get("type") or ("recording rule" if ":" in name else "")
        help_text = _clip(str(info.get("help") or ""), HELP_CHARS)
        lines.append(" ".join(x for x in (name, f"[{kind}]" if kind else "", help_text) if x))
    if len(names) > METRIC_CAP:
        lines.append(
            f"... {len(names) - METRIC_CAP} more omitted (cap {METRIC_CAP}); narrow with contains or service"
        )
    return ToolResult(text="\n".join(lines), raw={"names": names})


def promql_range(
    http: httpx.Client, base: str, query: str, minutes: int = 15, step_s: int = 15
) -> ToolResult:
    if not query.strip():
        raise ToolError("query is empty")
    minutes = _check_range("minutes", minutes, 1, 120)
    step = _check_range("step_s", step_s, 1, 3600)
    end = time.time()
    start = end - minutes * 60
    params = {"query": query, "start": f"{start:.3f}", "end": f"{end:.3f}", "step": str(step)}
    body = prometheus(http, base, "/api/v1/query_range", params)
    series = body["data"].get("result", [])
    if not series:
        return ToolResult(text="no series", raw=body)
    parts = []
    for s in series[:RANGE_SERIES_CAP]:
        points = [(float(ts), float(v)) for ts, v in s["values"]]
        parts.append(summarize.summarize_series(points, label=_labels(s["metric"], drop=("__name__",))))
    if len(series) > RANGE_SERIES_CAP:
        parts.append(f"... {len(series) - RANGE_SERIES_CAP} more series omitted (cap {RANGE_SERIES_CAP})")
    return ToolResult(text="\n".join(parts), raw=body)


def alerts_active(http: httpx.Client, base: str) -> ToolResult:
    body = prometheus(http, base, "/api/v1/alerts", {})
    alerts = [a for a in body["data"].get("alerts", []) if a.get("state") in ("firing", "pending")]
    if not alerts:
        return ToolResult(text="no firing or pending alerts", raw=body)
    alerts.sort(key=lambda a: (a["state"] != "firing", a.get("labels", {}).get("alertname", "")))
    lines = []
    for a in alerts[:ALERT_CAP]:
        labels = a.get("labels", {})
        ann = a.get("annotations", {})
        summary = ann.get("summary") or ann.get("description") or "-"
        since = str(a.get("activeAt", "?"))[:19]
        lines.append(
            f"{a['state']} {labels.get('alertname', '?')} {_labels(labels, drop=('alertname',))}"
            f" since {since} - {summary}"
        )
    if len(alerts) > ALERT_CAP:
        lines.append(f"... {len(alerts) - ALERT_CAP} more alerts omitted")
    return ToolResult(text="\n".join(lines), raw=body)


def logs_search(
    http: httpx.Client,
    base: str,
    service: str,
    contains: str | None = None,
    level: str | None = None,
    minutes: int = 10,
    limit: int = 500,
    *,
    stream_label: str = "service_name",
) -> ToolResult:
    check_service(service)
    if level is not None and level not in LEVELS:
        raise ToolError(f"level must be one of {', '.join(LEVELS)}, got {level!r}")
    minutes = _check_range("minutes", minutes, 1, 60)
    limit = _check_range("limit", limit, 1, 2000)
    parts = [f'{{{stream_label}="{service}"}}']
    if level:
        # any case: Loki's own detected_level is lowercase ("error"); OTel severity text is "ERROR"
        parts.append(f'| detected_level=~"(?i){level}"')
    if contains:
        parts.append(f'|= "{_escape_logql(contains)}"')
    now_ns = time.time_ns()
    params = {
        "query": " ".join(parts),
        "start": str(now_ns - minutes * 60 * 10**9),
        "end": str(now_ns),
        "limit": str(limit),
        "direction": "backward",
    }
    body = get_json(http, f"{base}/loki/api/v1/query_range", params)
    entries: list[tuple[int, str, dict[str, str]]] = []
    for stream in body.get("data", {}).get("result", []):
        labels = stream.get("stream", {})
        for value in stream.get("values", []):
            entries.append((int(value[0]), str(value[1]), labels))
    if not entries:
        return ToolResult(text=f"no log lines for service={service} in last {minutes} min", raw=body)
    entries.sort(key=lambda e: e[0], reverse=True)
    lines = [e[1] for e in entries]
    header = f"{len(lines)} lines in last {minutes} min"
    if len(lines) >= limit:
        header += " (limit reached; narrow the search)"
    recent = []
    for _, line, labels in entries[:LOG_RECENT]:
        bits = ["recent:"]
        level_name = labels.get("detected_level") or labels.get("severity_text")
        if level_name:
            bits.append(level_name)
        if labels.get("trace_id"):
            bits.append(f"trace_id={labels['trace_id']}")
        bits.append(line[:RECENT_CHARS])
        recent.append(" ".join(bits))
    text = "\n".join([header, summarize.log_templates(lines, k=LOG_TEMPLATE_K), *recent])
    return ToolResult(text=text, raw=body)


def traces_search(
    http: httpx.Client,
    base: str,
    service: str | None = None,
    min_duration_ms: int | None = None,
    status_error: bool | None = None,
    minutes: int = 10,
    limit: int = 10,
) -> ToolResult:
    clauses: list[str] = []
    if service is not None:
        clauses.append(f'resource.service.name="{check_service(service)}"')
    if min_duration_ms is not None:
        if min_duration_ms < 0:
            raise ToolError("min_duration_ms must be >= 0")
        clauses.append(f"duration>{int(min_duration_ms)}ms")
    if status_error:
        clauses.append("status=error")
    query = "{" + " && ".join(clauses) + "}"
    minutes = _check_range("minutes", minutes, 1, 60)
    limit = _check_range("limit", limit, 1, TRACE_LIMIT_MAX)
    now = time.time()
    params = {"q": query, "start": str(int(now - minutes * 60)), "end": str(int(now)), "limit": str(limit)}
    body = get_json(http, f"{base}/api/search", params)
    traces = body.get("traces", [])
    if not traces:
        return ToolResult(text=f"no traces for {query} in last {minutes} min", raw=body)
    lines = [
        f"trace={_norm_trace_id(str(t.get('traceID', '?')))} service={t.get('rootServiceName', '?')} "
        f"name={t.get('rootTraceName', '?')} duration={t.get('durationMs', '?')}ms"
        for t in traces
    ]
    return ToolResult(text="\n".join([f"{len(traces)} traces for {query}", *lines]), raw=body)


def trace_get(http: httpx.Client, base: str, trace_id: str) -> ToolResult:
    if not _TRACE_ID_RE.fullmatch(trace_id):
        raise ToolError(f"invalid trace_id {trace_id!r}: expected 16 to 32 lowercase hex characters")
    trace_id = _norm_trace_id(trace_id)
    body = get_json(http, f"{base}/api/traces/{trace_id}", {})
    spans = _flatten_spans(body)
    if not spans:
        return ToolResult(text=f"trace {trace_id}: no spans", raw=body)
    return ToolResult(text=_render_trace(trace_id, spans), raw=body)


def _schema(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        out["required"] = required
    return out


_QUERY = {"type": "string", "description": "PromQL expression"}
_SERVICE = {"type": "string", "pattern": "^[a-z0-9-]+$"}


def make_tools(
    ep: Endpoints,
    client: httpx.Client | None = None,
    *,
    loki_service_label: str = "service_name",
    logs: tuple[str, Any] | None = None,
    traces: tuple[str, Any, Any] | None = None,
) -> list[Tool]:
    """Read-only Prometheus, log and trace tools bound to the given endpoints.

    `logs` = (store name, search fn) and `traces` = (store name, search fn, get fn) swap in
    another backend behind the same tool names; by default Loki and Tempo, as in the lab.
    """
    http = client if client is not None else httpx.Client(timeout=HTTP_TIMEOUT_S)
    log_store, log_fn = logs or ("Loki", partial(logs_search, http, ep.loki, stream_label=loki_service_label))
    trace_store, search_fn, get_fn = traces or (
        "Tempo",
        partial(traces_search, http, ep.tempo),
        partial(trace_get, http, ep.tempo),
    )
    return [
        Tool(
            "promql_instant",
            "Evaluate a PromQL expression at one instant (default now) against Prometheus. Returns one line "
            "per series as `{labels} = value`, largest value first, capped at 40 series. Use it for current "
            "levels, ratios and error rates, for example `service:http_error_ratio:rate30s` (5xx ratio per "
            'service) or `sum by (service) (rate(http_server_requests_total{code=~"5.."}[1m]))`. Do not '
            "guess metric names: list them with metrics_list.",
            _schema(
                {"query": _QUERY, "time": {"type": "number", "description": "unix seconds; default now"}},
                ["query"],
            ),
            partial(promql_instant, http, ep.prometheus),
        ),
        Tool(
            "metrics_list",
            "List the metric names Prometheus currently holds, with type and help text, recording rules "
            "first (pre-aggregated per service, e.g. service:http_error_ratio:rate30s). Optional filters: "
            "`contains`, a case-insensitive substring of the name, and `service`, only metrics that carry "
            "that service label. Capped at 60 names. Call it before writing PromQL so queries use names "
            "that exist.",
            _schema(
                {
                    "contains": {"type": "string", "description": "substring of the metric name"},
                    "service": _SERVICE,
                }
            ),
            partial(metrics_list, http, ep.prometheus),
        ),
        Tool(
            "promql_range",
            "Evaluate a PromQL expression over the last `minutes` (1 to 120) at a fixed `step_s` against "
            "Prometheus. Each series is summarized (count, first/last, min/max, p50/p99, change points), "
            "capped at 20 series. Use it to see when a metric moved and how it evolved, not for raw samples.",
            _schema(
                {
                    "query": _QUERY,
                    "minutes": {"type": "integer", "minimum": 1, "maximum": 120, "default": 15},
                    "step_s": {"type": "integer", "minimum": 1, "default": 15},
                },
                ["query"],
            ),
            partial(promql_range, http, ep.prometheus),
        ),
        Tool(
            "alerts_active",
            "List the Prometheus alerts that are currently firing or pending, firing first. Each line gives "
            "the state, alert name, labels other than alertname, when it became active, and its summary. Use "
            "it to see which alerts are already open before you investigate.",
            _schema({}),
            partial(alerts_active, http, ep.prometheus),
        ),
        Tool(
            "logs_search",
            f"Search {log_store} logs for one service over the last `minutes` (1 to 60), newest first, "
            "up to `limit` "
            "lines (max 2000). Optional filters: `level` (DEBUG, INFO, WARN or ERROR) and `contains`, a "
            "literal substring. Output is a template summary of the matched lines followed by up to 5 recent "
            "raw lines, each with its trace_id when present. Use it to find error messages and the trace ids "
            "to follow up with trace_get.",
            _schema(
                {
                    "service": _SERVICE,
                    "contains": {"type": "string", "description": "literal substring to match"},
                    "level": {"type": "string", "enum": list(LEVELS)},
                    "minutes": {"type": "integer", "minimum": 1, "maximum": 60, "default": 10},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 2000, "default": 500},
                },
                ["service"],
            ),
            log_fn,
        ),
        Tool(
            "traces_search",
            f"Search {trace_store} for traces over the last `minutes` (1 to 60), "
            "optionally filtered by service, "
            "minimum duration in milliseconds, or error status. Returns one line per trace with its root "
            "service, root span name and duration. Use it to find slow or failing requests, then open one "
            "with trace_get.",
            _schema(
                {
                    "service": _SERVICE,
                    "min_duration_ms": {"type": "integer", "minimum": 0},
                    "status_error": {"type": "boolean"},
                    "minutes": {"type": "integer", "minimum": 1, "maximum": 60, "default": 10},
                    "limit": {"type": "integer", "minimum": 1, "maximum": TRACE_LIMIT_MAX, "default": 10},
                }
            ),
            search_fn,
        ),
        Tool(
            "trace_get",
            f"Fetch one {trace_store} trace by its hex trace id (16 to 32 characters). "
            "Returns the span tree indented "
            "by call depth with children in start order, service, span name, duration, status and error "
            "message, capped at 60 spans, followed by the 5 spans with the most self-time. Use it to see "
            "where time or errors sit inside a request.",
            _schema({"trace_id": {"type": "string", "pattern": "^[0-9a-f]{16,32}$"}}, ["trace_id"]),
            get_fn,
        ),
    ]
