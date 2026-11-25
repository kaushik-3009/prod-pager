"""Other log and trace stores behind the same tools: Elasticsearch/OpenSearch and
VictoriaLogs for `logs_search`, Jaeger and Zipkin for `traces_search` and `trace_get`.

The model sees one tool per kind whichever store is configured, and the same
summaries (log templates, an indented span tree). All calls are HTTP reads:
Elasticsearch `_search`, VictoriaLogs' LogsQL query API, Jaeger's query API and
Zipkin's v2 API.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

import httpx

from pageragent import summarize
from pageragent.tools.base import ToolError, ToolResult, check_service
from pageragent.tools.observability import (
    _TRACE_ID_RE,
    LEVELS,
    LOG_RECENT,
    LOG_TEMPLATE_K,
    RECENT_CHARS,
    TRACE_LIMIT_MAX,
    _check_range,
    _norm_trace_id,
    _render_trace,
    _Span,
)


def _json(http: httpx.Client, method: str, url: str, **kw: Any) -> Any:
    try:
        r = http.request(method, url, timeout=10.0, **kw)
    except httpx.HTTPError as e:
        raise ToolError(f"{url.split('?')[0]} unreachable: {type(e).__name__}") from e
    if r.status_code >= 400:
        raise ToolError(f"HTTP {r.status_code} from {url.split('?')[0]}: {r.text[:300]}")
    return r.json()


# ---- Elasticsearch / OpenSearch logs ---------------------------------------------


@dataclass(frozen=True)
class ElasticFields:
    index: str = "logs-*"
    time_field: str = "@timestamp"
    message_field: str = "message"
    service_field: str = "service.name"
    level_field: str = "log.level"


def _get(doc: dict[str, Any], dotted: str) -> Any:
    """A field from _source, by dotted name or as a flattened key."""
    if dotted in doc:
        return doc[dotted]
    cur: Any = doc
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _exact(field: str, values: set[str]) -> dict[str, Any]:
    """Exact match on a keyword field or on the `.keyword` copy dynamic mappings add to text fields."""
    terms = [{"term": {f: v}} for v in sorted(values) for f in (field, f"{field}.keyword")]
    return {"bool": {"should": terms, "minimum_should_match": 1}}


def es_logs_search(
    http: httpx.Client,
    base: str,
    fields: ElasticFields,
    headers: dict[str, str],
    service: str,
    contains: str | None = None,
    level: str | None = None,
    minutes: int = 10,
    limit: int = 500,
) -> ToolResult:
    check_service(service)
    if level is not None and level not in LEVELS:
        raise ToolError(f"level must be one of {', '.join(LEVELS)}, got {level!r}")
    minutes = _check_range("minutes", minutes, 1, 60)
    limit = _check_range("limit", limit, 1, 2000)
    filters: list[dict[str, Any]] = [
        {"range": {fields.time_field: {"gte": f"now-{minutes}m"}}},
        _exact(fields.service_field, {service}),
    ]
    if level:  # ERROR, error and Error all count
        filters.append(_exact(fields.level_field, {level, level.lower(), level.title()}))
    if contains:
        filters.append({"match_phrase": {fields.message_field: contains}})
    body = {
        "size": limit,
        # unmapped_type: an index in the pattern without this field yields no hits instead of an error
        "sort": [{fields.time_field: {"order": "desc", "unmapped_type": "date"}}],
        "query": {"bool": {"filter": filters}},
        "_source": [fields.time_field, fields.message_field, fields.level_field, "trace_id", "trace.id"],
        "track_total_hits": True,
    }
    url = f"{base}/{fields.index}/_search"
    res = _json(http, "POST", url, json=body, headers={"Content-Type": "application/json", **headers})
    hits = (res.get("hits") or {}).get("hits") or []
    total = ((res.get("hits") or {}).get("total") or {}).get("value", len(hits))
    if not hits:
        return ToolResult(text=f"no log lines for service={service} in last {minutes} min", raw={"total": 0})
    docs = [h.get("_source") or {} for h in hits]
    lines = [str(_get(d, fields.message_field) or "") for d in docs]
    header = f"{total} lines in last {minutes} min (showing {len(lines)})"
    if total > len(lines):
        header += "; narrow the search"
    recent = []
    for d in docs[:LOG_RECENT]:
        bits = ["recent:"]
        if lv := _get(d, fields.level_field):
            bits.append(str(lv))
        if tid := (_get(d, "trace_id") or _get(d, "trace.id")):
            bits.append(f"trace_id={tid}")
        bits.append(str(_get(d, fields.message_field) or "")[:RECENT_CHARS])
        recent.append(" ".join(bits))
    text = "\n".join([header, summarize.log_templates(lines, k=LOG_TEMPLATE_K), *recent])
    return ToolResult(text=text, raw={"total": total})


# ---- Jaeger -----------------------------------------------------------------------


def _jaeger_spans(trace: dict[str, Any]) -> list[_Span]:
    procs = trace.get("processes") or {}
    spans = []
    for s in trace.get("spans") or []:
        tags = {t.get("key"): t.get("value") for t in s.get("tags") or []}
        parent = next(
            (r.get("spanID") for r in s.get("references") or [] if r.get("refType") == "CHILD_OF"), ""
        )
        error = str(tags.get("error", "")).lower() == "true" or tags.get("otel.status_code") == "ERROR"
        spans.append(
            _Span(
                span_id=str(s.get("spanID", "")),
                parent_id=str(parent or ""),
                service=str((procs.get(s.get("processID")) or {}).get("serviceName", "?")),
                name=str(s.get("operationName", "?")),
                start_ns=int(s.get("startTime") or 0) * 1000,
                duration_ms=int(s.get("duration") or 0) / 1000,
                status="error" if error else "ok",
                message=str(tags.get("otel.status_description") or tags.get("error.message") or ""),
            )
        )
    return spans


def _root(spans: list[_Span]) -> _Span | None:
    ids = {s.span_id for s in spans}
    roots = [s for s in spans if not s.parent_id or s.parent_id not in ids]
    return min(roots, key=lambda s: s.start_ns) if roots else None


def _search_lines(label: str, traces: list[tuple[str, list[_Span]]]) -> ToolResult:
    if not traces:
        return ToolResult(text=f"no traces for {label}")
    lines = [f"{len(traces)} traces for {label}"]
    for tid, spans in traces:
        r = _root(spans)
        errors = sum(1 for s in spans if s.status == "error")
        lines.append(
            f"trace={tid} service={r.service if r else '?'} name={r.name if r else '?'}"
            f" duration={r.duration_ms if r else 0:.0f}ms spans={len(spans)}"
            + (f" errors={errors}" if errors else "")
        )
    return ToolResult(text="\n".join(lines))


def jaeger_traces_search(
    http: httpx.Client,
    base: str,
    service: str | None = None,
    min_duration_ms: int | None = None,
    status_error: bool | None = None,
    minutes: int = 10,
    limit: int = 10,
) -> ToolResult:
    if service is None:
        raise ToolError("Jaeger needs a service: call traces_search with service=<name>")
    params: dict[str, Any] = {
        "service": check_service(service),
        "lookback": f"{_check_range('minutes', minutes, 1, 60)}m",
        "limit": _check_range("limit", limit, 1, TRACE_LIMIT_MAX),
    }
    if min_duration_ms is not None:
        params["minDuration"] = f"{int(min_duration_ms)}ms"
    if status_error:
        params["tags"] = json.dumps({"error": "true"})
    data = _json(http, "GET", f"{base}/api/traces", params=params).get("data") or []
    traces = [(_norm_trace_id(str(t.get("traceID", "?"))), _jaeger_spans(t)) for t in data]
    traces.sort(key=lambda t: -max((s.start_ns for s in t[1]), default=0))
    label = f"service={service}" + (" errors only" if status_error else "") + f" in last {minutes} min"
    return _search_lines(label, traces)


def jaeger_trace_get(http: httpx.Client, base: str, trace_id: str) -> ToolResult:
    if not _TRACE_ID_RE.fullmatch(trace_id):
        raise ToolError(f"invalid trace_id {trace_id!r}: expected 16 to 32 lowercase hex characters")
    data = _json(http, "GET", f"{base}/api/traces/{trace_id}").get("data") or []
    spans = _jaeger_spans(data[0]) if data else []
    if not spans:
        return ToolResult(text=f"trace {trace_id}: no spans")
    return ToolResult(text=_render_trace(trace_id, spans))


# ---- Zipkin -----------------------------------------------------------------------


def _zipkin_spans(trace: list[dict[str, Any]]) -> list[_Span]:
    spans = []
    for s in trace:
        tags = s.get("tags") or {}
        spans.append(
            _Span(
                span_id=str(s.get("id", "")),
                parent_id=str(s.get("parentId") or ""),
                service=str((s.get("localEndpoint") or {}).get("serviceName", "?")),
                name=str(s.get("name", "?")),
                start_ns=int(s.get("timestamp") or 0) * 1000,
                duration_ms=int(s.get("duration") or 0) / 1000,
                status="error" if "error" in tags else "ok",
                message=str(tags.get("error", "")) if tags.get("error") not in (None, "", "true") else "",
            )
        )
    return spans


def zipkin_traces_search(
    http: httpx.Client,
    base: str,
    service: str | None = None,
    min_duration_ms: int | None = None,
    status_error: bool | None = None,
    minutes: int = 10,
    limit: int = 10,
) -> ToolResult:
    minutes = _check_range("minutes", minutes, 1, 60)
    params: dict[str, Any] = {
        "endTs": int(time.time() * 1000),
        "lookback": minutes * 60_000,
        "limit": _check_range("limit", limit, 1, TRACE_LIMIT_MAX),
    }
    if service is not None:
        params["serviceName"] = check_service(service)
    if min_duration_ms is not None:
        params["minDuration"] = int(min_duration_ms) * 1000  # microseconds
    if status_error:
        params["annotationQuery"] = "error"
    data = _json(http, "GET", f"{base}/api/v2/traces", params=params) or []
    traces = [(_norm_trace_id(str(t[0].get("traceId", "?"))), _zipkin_spans(t)) for t in data if t]
    label = (
        f"service={service or 'any'}" + (" errors only" if status_error else "") + f" in last {minutes} min"
    )
    return _search_lines(label, traces)


def zipkin_trace_get(http: httpx.Client, base: str, trace_id: str) -> ToolResult:
    if not _TRACE_ID_RE.fullmatch(trace_id):
        raise ToolError(f"invalid trace_id {trace_id!r}: expected 16 to 32 lowercase hex characters")
    try:
        data = _json(http, "GET", f"{base}/api/v2/trace/{trace_id}") or []
    except ToolError as e:
        if "HTTP 404" in str(e):
            return ToolResult(text=f"trace {trace_id}: no spans")
        raise
    return ToolResult(text=_render_trace(trace_id, _zipkin_spans(data)))


# ---- VictoriaLogs ------------------------------------------------------------------


@dataclass(frozen=True)
class VictoriaFields:
    service_field: str = "service.name"
    level_field: str = "level"


def _lq(s: str) -> str:
    """A LogsQL quoted string or field name: JSON string escaping."""
    return json.dumps(s, ensure_ascii=False)


def _vl_query(http: httpx.Client, base: str, headers: dict[str, str], query: str) -> list[dict[str, Any]]:
    url = f"{base}/select/logsql/query"
    try:
        r = http.post(url, data={"query": query}, headers=headers, timeout=10.0)
    except httpx.HTTPError as e:
        raise ToolError(f"{url} unreachable: {type(e).__name__}") from e
    if r.status_code >= 400:
        raise ToolError(f"HTTP {r.status_code} from {url}: {r.text[:300]}")
    out = []
    for line in r.text.splitlines():  # one JSON object per matching log line
        if line.strip():
            row = json.loads(line)
            if isinstance(row, dict):
                out.append(row)
    return out


def vl_logs_search(
    http: httpx.Client,
    base: str,
    fields: VictoriaFields,
    headers: dict[str, str],
    service: str,
    contains: str | None = None,
    level: str | None = None,
    minutes: int = 10,
    limit: int = 500,
) -> ToolResult:
    check_service(service)
    if level is not None and level not in LEVELS:
        raise ToolError(f"level must be one of {', '.join(LEVELS)}, got {level!r}")
    minutes = _check_range("minutes", minutes, 1, 60)
    limit = _check_range("limit", limit, 1, 2000)
    parts = [f"_time:{minutes}m", f"{_lq(fields.service_field)}:={_lq(service)}"]
    if level:  # ERROR, error and Error all count
        variants = ", ".join(_lq(v) for v in sorted({level, level.lower(), level.title()}))
        parts.append(f"{_lq(fields.level_field)}:in({variants})")
    if contains:
        parts.append(_lq(contains))  # phrase match on the message, like Elasticsearch's match_phrase
    where = " ".join(parts)
    counted = _vl_query(http, base, headers, f"{where} | stats count() n")
    total = int(counted[0].get("n", 0)) if counted else 0
    if total == 0:
        return ToolResult(text=f"no log lines for service={service} in last {minutes} min", raw={"total": 0})
    rows = _vl_query(http, base, headers, f"{where} | sort by (_time desc) | limit {limit}")
    lines = [str(r.get("_msg") or "") for r in rows]
    header = f"{total} lines in last {minutes} min (showing {len(lines)})"
    if total > len(lines):
        header += "; narrow the search"
    recent = []
    for r in rows[:LOG_RECENT]:
        bits = ["recent:"]
        if lv := r.get(fields.level_field):
            bits.append(str(lv))
        if tid := (r.get("trace_id") or r.get("trace.id") or r.get("traceID")):
            bits.append(f"trace_id={tid}")
        bits.append(str(r.get("_msg") or "")[:RECENT_CHARS])
        recent.append(" ".join(bits))
    text = "\n".join([header, summarize.log_templates(lines, k=LOG_TEMPLATE_K), *recent])
    return ToolResult(text=text, raw={"total": total})
