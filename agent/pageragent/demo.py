"""`pager demo`: one investigation of a small fictional shop, with nothing to set up.

A local HTTP server plays Prometheus, Loki and a Gitea-style code host for three
services (checkout -> orders -> payments). Thirteen minutes ago a commit to orders
broke its pricing; checkout fails because it calls orders; a payments config change
41 minutes ago is a decoy. Pager investigates the resulting page with its normal
tools, validator and report.

With OPENROUTER_API_KEY or ANTHROPIC_API_KEY set (or --config naming a [model]), a
live model investigates. Without one, a recorded live run is replayed: the model's
recorded responses drive the same tools against the same data, and the output says so.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

SERVICES = ("checkout", "orders", "payments")
ONSET_S = 12 * 60  # the incident began this long ago
REPO = "shop/platform"

# per service: requests/s, error ratio before and after onset, p99 seconds before and after
PROFILE = {
    "checkout": (9.5, 0.001, 0.31, 0.11, 0.52),
    "orders": (9.6, 0.001, 0.33, 0.08, 0.41),
    "payments": (6.2, 0.002, 0.002, 0.09, 0.09),
}
METRICS = {
    "service:http_error_ratio:rate5m": (
        "gauge",
        "Share of requests answered 5xx, per service (recording rule)",
    ),
    "service:http_requests:rate5m": ("gauge", "Requests per second, per service (recording rule)"),
    "service:http_latency_p99:5m": ("gauge", "p99 latency in seconds, per service (recording rule)"),
    "http_requests_total": ("counter", "HTTP requests served, by service and status code"),
    "process_resident_memory_bytes": ("gauge", "Resident memory size in bytes"),
    "up": ("gauge", "1 if the target was scraped"),
}
MEMORY = {"checkout": 182e6, "orders": 214e6, "payments": 166e6}


def _value(metric: str, service: str, ago: float, query: str) -> float:
    rps, err0, err1, p0, p1 = PROFILE[service]
    after = ago < ONSET_S
    err, p99 = (err1, p1) if after else (err0, p0)
    if metric == "service:http_error_ratio:rate5m":
        return err
    if metric == "service:http_requests:rate5m":
        return rps
    if metric == "service:http_latency_p99:5m":
        return p99
    if metric == "http_requests_total":
        five_xx = bool(re.search(r'code\s*(=~|=)\s*"5', query))
        if "/" in query and five_xx:
            return err  # an error ratio written by hand
        rate = rps * err if five_xx else rps
        return rate if re.search(r"\b(rate|irate|increase)\(", query) else rate * 86400
    if metric == "process_resident_memory_bytes":
        return MEMORY[service]
    return 1.0  # up


def _services(query: str) -> list[str]:
    m = re.search(r'service\s*=\s*"([a-z0-9-]+)"', query)
    if m:
        return [m.group(1)] if m.group(1) in SERVICES else []
    m = re.search(r'service\s*=~\s*"([^"]+)"', query)
    if m:
        return [s for s in SERVICES if re.fullmatch(m.group(1), s)]
    return list(SERVICES)


def _series(query: str, times: list[float], now: float) -> list[dict[str, Any]]:
    """Answer a PromQL query from the scenario: known metrics, a service filter, by (service)."""
    if query.strip() in ("vector(1)", "1"):
        return [{"metric": {}, "values": [[t, "1"] for t in times]}]
    metric = next((m for m in sorted(METRICS, key=len, reverse=True) if m in query), None)
    if metric is None:
        return []
    services = _services(query)
    if not services:
        return []
    grouped = bool(re.search(r"by\s*\(\s*service", query)) or ":" in metric
    aggregated = bool(re.search(r"\b(sum|avg|max|min|count)\s*(by\s*\([^)]*\)\s*)?\(", query))
    if aggregated and not grouped:
        combine = max if metric.endswith(("ratio:rate5m", "p99:5m")) or "/" in query else sum
        values = [[t, f"{combine(_value(metric, s, now - t, query) for s in services):.6g}"] for t in times]
        return [{"metric": {}, "values": values}]
    out = []
    for s in services:
        labels = {"service": s} if aggregated or ":" in metric else {"__name__": metric, "service": s}
        values = [[t, f"{_value(metric, s, now - t, query):.6g}"] for t in times]
        out.append({"metric": labels, "values": values})
    return out


def _log_lines(service: str, now: float) -> list[tuple[float, str, str]]:
    """(timestamp, level, line), newest first, for the last hour."""
    rows: list[tuple[float, str, str]] = []
    for i in range(0, 3600, 4):
        t = now - i
        n = 90000 - i
        if service == "orders":
            if i < ONSET_S and i % 12 != 0:
                rows.append(
                    (t, "error", f"pricing failed for order {n}: bulk discount: division by zero (tier 0)")
                )
            else:
                rows.append((t, "info", f"order {n} priced in {8 + i % 7} ms"))
        elif service == "checkout":
            if i < ONSET_S and i % 12 != 0:
                rows.append((t, "error", f"POST /checkout 502: upstream orders returned 500 (order {n})"))
            else:
                rows.append((t, "info", f"POST /checkout 200 in {40 + i % 30} ms"))
        elif service == "payments":
            rows.append((t, "info", f"charge {n} ok in {30 + i % 20} ms"))
    if service == "payments":
        rows.append((now - 41 * 60, "warn", "config reloaded: client timeout 2s -> 3s"))
        rows.sort(reverse=True)
    return rows


def _commits(now: float) -> list[dict[str, Any]]:
    def iso(ago: float) -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - ago))

    raw = [
        (
            13 * 60,
            "Dana Ops",
            "Refactor bulk discount calculation (#412)",
            ["services/orders/pricing.go", "services/orders/pricing_test.go"],
        ),
        (
            41 * 60,
            "Lee Build",
            "payments: raise client timeout to 3s (#409)",
            ["services/payments/client.go"],
        ),
        (3 * 3600, "Sam Ito", "checkout: log upstream status codes (#405)", ["services/checkout/handler.go"]),
        (26 * 3600, "Dana Ops", "orders: add discount tiers (#398)", ["services/orders/tiers.go"]),
    ]
    return [
        {
            "sha": hashlib.sha256(title.encode()).hexdigest()[:40],  # stable across runs, so replays match
            "commit": {
                "author": {"name": who, "date": iso(ago)},
                "committer": {"date": iso(ago)},
                "message": title,
            },
            "files": [{"filename": f} for f in files],
        }
        for i, (ago, who, title, files) in enumerate(raw)
    ]


class _Handler(BaseHTTPRequestHandler):
    server_version = "pager-demo"

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _json(self, body: Any, code: int = 200) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        u = urlsplit(self.path)
        q = {k: v[-1] for k, v in parse_qs(u.query).items()}
        now = time.time()
        p = u.path
        if p.startswith("/api/v1/"):
            return self._prometheus(p.removeprefix("/api/v1/"), q, now)
        if p == "/l/loki/api/v1/query_range":
            return self._loki(q, now)
        if p in ("/l/ready",):
            return self._json({"ready": True})
        if p.startswith(f"/git/api/v1/repos/{REPO}"):
            return self._git(p.removeprefix(f"/git/api/v1/repos/{REPO}"), q, now)
        return self._json({"error": "not found"}, 404)

    def _prometheus(self, path: str, q: dict[str, str], now: float) -> None:
        ok = {"status": "success"}
        if path == "query":
            series = _series(q.get("query", ""), [now], now)
            result = [{"metric": s["metric"], "value": s["values"][0]} for s in series]
            return self._json({**ok, "data": {"resultType": "vector", "result": result}})
        if path == "query_range":
            start, end, step = float(q["start"]), float(q["end"]), max(float(q.get("step", 15)), 1.0)
            times = [start + i * step for i in range(int((end - start) / step) + 1)][-2000:]
            series = _series(q.get("query", ""), times, now)
            return self._json({**ok, "data": {"resultType": "matrix", "result": series}})
        if path == "label/__name__/values":
            return self._json({**ok, "data": sorted(METRICS)})
        if path == "metadata":
            return self._json({**ok, "data": {m: [{"type": t, "help": h}] for m, (t, h) in METRICS.items()}})
        if path == "alerts":
            since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - ONSET_S + 120))
            alert = {
                "labels": {"alertname": "HighErrorRate", "service": "checkout", "severity": "page"},
                "annotations": {"summary": "checkout: more than 5% of requests failing for 5 minutes"},
                "state": "firing",
                "activeAt": since,
            }
            return self._json({**ok, "data": {"alerts": [alert]}})
        if path == "status/buildinfo":
            return self._json({**ok, "data": {"version": "pager-demo"}})
        return self._json({"status": "error", "error": f"unsupported in the demo: {path}"}, 400)

    def _loki(self, q: dict[str, str], now: float) -> None:
        query = q.get("query", "")
        m = re.search(r'service_name\s*=\s*"([a-z0-9-]+)"', query)
        service = m.group(1) if m else ""
        level = re.search(r'detected_level\s*=~?\s*"(?:\(\?i\))?([A-Za-z]+)"', query)
        needle = re.search(r'\|=\s*"((?:[^"\\]|\\.)*)"', query)
        start, end = int(q.get("start", 0)) / 1e9, int(q.get("end", now * 1e9)) / 1e9
        limit = int(q.get("limit", 500))
        rows = [r for r in _log_lines(service, now) if start <= r[0] <= end] if service in SERVICES else []
        if level:
            rows = [r for r in rows if r[1] == level.group(1).lower()]
        if needle:
            text = needle.group(1).replace('\\"', '"').replace("\\\\", "\\")
            rows = [r for r in rows if text in r[2]]
        streams: dict[str, list[list[str]]] = {}
        for t, lv, line in rows[:limit]:
            streams.setdefault(lv, []).append([str(int(t * 1e9)), line])
        result = [
            {"stream": {"service_name": service, "detected_level": lv}, "values": v}
            for lv, v in streams.items()
        ]
        return self._json({"status": "success", "data": {"resultType": "streams", "result": result}})

    def _git(self, path: str, q: dict[str, str], now: float) -> None:
        if path == "":
            return self._json({"full_name": REPO})
        if path == "/commits":
            commits = _commits(now)
            if q.get("path"):
                commits = [c for c in commits if any(f["filename"].startswith(q["path"]) for f in c["files"])]
            if q.get("since"):
                since = _epoch(q["since"])
                commits = [c for c in commits if _epoch(c["commit"]["committer"]["date"]) >= since]
            return self._json(commits[: int(q.get("limit", 30))])
        if path == "/releases":
            when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 12 * 60))
            return self._json([{"tag_name": "orders-v1.4.0", "name": "orders 1.4.0", "published_at": when}])
        return self._json({"message": "not found"}, 404)


def _epoch(iso: str) -> float:
    return float(calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")))


def start_shop() -> tuple[ThreadingHTTPServer, str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def demo_config(base: str, model: dict[str, Any] | None = None) -> Any:
    from .config import parse

    raw: dict[str, Any] = {
        "system": {
            "name": "the demo shop",
            "description": "Three services: checkout calls orders, orders calls payments.",
            "dependencies": {"checkout": ["orders"], "orders": ["payments"], "payments": []},
        },
        "sources": {
            "prometheus": {"url": base, "service_label": "service"},
            "loki": {"url": f"{base}/l", "service_label": "service_name"},
            "code": {
                "provider": "gitea",
                "url": f"{base}/git",
                "services": {s: {"repo": REPO, "path": f"services/{s}"} for s in SERVICES},
            },
        },
        "limits": {"max_llm_calls": 30, "deadline_s": 300, "max_cost_usd": 0.05},
    }
    if model:
        raw["model"] = model
    return parse(raw, env=dict(os.environ))


def page() -> list[dict[str, Any]]:
    starts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ONSET_S + 120))
    return [
        {
            "status": "firing",
            "labels": {"alertname": "HighErrorRate", "service": "checkout", "severity": "page"},
            "annotations": {"summary": "checkout: more than 5% of requests failing for 5 minutes"},
            "startsAt": starts,
        }
    ]


def recorded() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(resources.files("pageragent").joinpath("demo_replay.json").read_text())
    return data


def choose_model(model_section: dict[str, Any] | None, replay: bool) -> tuple[Any, str]:
    """A live model when a key or a [model] section is given, else the recorded replay."""
    from .llm import ScriptedModel

    if not replay:
        cfg = None
        if model_section:
            cfg = demo_config("http://unused", model_section)
        elif os.environ.get("OPENROUTER_API_KEY"):
            cfg = demo_config("http://unused", {"backend": "openrouter", "name": "z-ai/glm-5.3-flash"})
        elif os.environ.get("ANTHROPIC_API_KEY"):
            cfg = demo_config("http://unused", {"backend": "anthropic"})
        if cfg is not None:
            from .service import model_from_config

            return model_from_config(cfg), "live"
    rec = recorded()
    return ScriptedModel(rec["responses"], name=f"replay of {rec['model']}"), "replay"


def run(
    out: Path, model_section: dict[str, Any] | None = None, replay: bool = False, log: Any = print
) -> int:
    from . import notify
    from .investigation import investigate
    from .service import budget_from_config

    model, mode = choose_model(model_section, replay)
    httpd, base = start_shop()
    try:
        cfg = demo_config(base)
        alerts = page()
        incident = time.strftime("demo-%Y%m%d-%H%M%S", time.gmtime())
        if mode == "replay":
            rec = recorded()
            log(f"Replaying a recorded run of {rec['model']} ({rec['recorded']}): its responses drive the")
            log("same tools against the same data. Set OPENROUTER_API_KEY or ANTHROPIC_API_KEY, or pass")
            log("--config with a [model] section, to watch a model investigate live.\n")
        else:
            log(f"Live investigation with {getattr(model, 'name', 'the model')} (cost cap $0.05).\n")
        log("Page: HighErrorRate on checkout. Investigating ...\n")
        state = investigate(
            alerts,
            out / incident,
            incident,
            model,
            budget=budget_from_config(cfg),
            deadline_s=cfg.deadline_s,
            config=cfg,
        )
    finally:
        httpd.shutdown()
    for e in (json.loads(x) for x in (out / incident / "transcript.jsonl").read_text().splitlines()):
        if e.get("kind") == "tool":
            first = (e.get("text") or "").splitlines()[0][:110] if e.get("text") else ""
            log(f"  {e['evidence_id']:>3} {e['name']} {json.dumps(e['input'])}\n        {first}")
    report = state["report"]
    md = notify.markdown(incident, state["status"], report, alerts)
    (out / f"{incident}.md").write_text(md)
    log("\n" + md)
    usage = state["usage"]
    if mode == "replay":
        cost = f", no model cost (the recorded run cost ${recorded()['cost_usd']:.4f})"
    else:
        cost = f", ${usage['cost_usd']:.4f}" if usage.get("cost_usd") else ""
    log(
        f"({mode}: {usage['llm_calls']} model calls, {usage['tool_calls']} tool calls{cost};"
        f" files in {out / incident})"
    )
    return 0 if report is not None else 1
