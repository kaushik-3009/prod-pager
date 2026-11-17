#!/usr/bin/env python3
"""End-to-end checks against the running lab (stdlib only, no project imports).

  smoke.py            request flow + metrics + trace + logs
  smoke.py --alert    also: stop inventory, wait for a critical alert at the
                      webhook sink, restart it, wait for the alert to resolve

Exits non-zero on the first failed check. Prints a JSON summary on success.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

GATEWAY = "http://localhost:8080"
PROM = "http://localhost:9090"
TEMPO = "http://localhost:3200"
LOKI = "http://localhost:3100"
SINK = "http://localhost:8099"
COMPOSE = ["docker", "compose", "-f", str(Path(__file__).resolve().parents[2] / "deploy" / "compose.yaml")]

SERVICES = ["gateway", "auth", "orders", "inventory", "payments", "notifications", "worker", "provider"]


class CheckFailed(Exception):
    pass


def http(
    method: str, url: str, body: Any = None, token: str | None = None, timeout: float = 5
) -> tuple[int, dict[str, str], Any]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, dict(r.headers), json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            parsed = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            parsed = raw.decode(errors="replace")
        return e.code, dict(e.headers), parsed


def poll(desc: str, fn, timeout: float, interval: float = 1.0):
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        try:
            last = fn()
            if last:
                return last
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            last = e
        time.sleep(interval)
    raise CheckFailed(f"timed out after {timeout}s waiting for: {desc} (last={last!r})")


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise CheckFailed(msg)
    print(f"  ok  {msg}")


def prom_query(q: str) -> list[dict[str, Any]]:
    _, _, body = http("GET", f"{PROM}/api/v1/query?" + urllib.parse.urlencode({"query": q}))
    return body["data"]["result"]


def services_in_trace(trace: Any) -> set[str]:
    """Collect service.name values from Tempo's OTLP-JSON (v1 or v2 API shape)."""
    found: set[str] = set()

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            if x.get("key") == "service.name" and isinstance(x.get("value"), dict):
                v = x["value"].get("stringValue")
                if v:
                    found.add(v)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(trace)
    return found


def flow() -> dict[str, Any]:
    print("request flow")
    poll(
        "gateway login",
        lambda: (
            http("POST", f"{GATEWAY}/api/login", {"email": "user1@example.test", "password": "password"})[0]
            == 200
        ),
        90,
        2,
    )
    st, _, body = http(
        "POST", f"{GATEWAY}/api/login", {"email": "user1@example.test", "password": "password"}
    )
    check(st == 200 and body.get("token"), "login with seeded user returns a token")
    tok = body["token"]
    st, _, _ = http("POST", f"{GATEWAY}/api/login", {"email": "user1@example.test", "password": "wrong"})
    check(st == 401, "wrong password is rejected with 401")
    st, _, _ = http("POST", f"{GATEWAY}/api/orders", {"product_id": 1, "qty": 1})
    check(st == 401, "order without token is rejected with 401")

    st, _, products = http("GET", f"{GATEWAY}/api/products")
    check(st == 200 and len(products) == 50, "products returns 50 items")

    st, hdrs, order = http("POST", f"{GATEWAY}/api/orders", {"product_id": 7, "qty": 2}, tok)
    check(st == 201 and order.get("order_id"), f"place order returns 201 (got {st} {order})")
    trace_id = hdrs.get("X-Trace-Id", "")
    check(len(trace_id) == 32, "gateway returns an X-Trace-Id")

    st, _, orders = http("GET", f"{GATEWAY}/api/orders", token=tok)
    check(
        st == 200 and any(o["id"] == order["order_id"] and o["status"] == "paid" for o in orders),
        "new order is listed with status paid",
    )

    # Generate a little traffic so every service has samples.
    for _ in range(10):
        http("GET", f"{GATEWAY}/api/products")
        http("POST", f"{GATEWAY}/api/orders", {"product_id": 3, "qty": 1}, tok)

    print("metrics")

    def all_services_reporting() -> list[str] | None:
        res = prom_query("sum by (service) (http_server_requests_total)")
        have = {r["metric"].get("service") for r in res if float(r["value"][1]) > 0}
        missing = [s for s in SERVICES if s != "worker" and s not in have]
        return None if missing else sorted(have)

    have = poll("http_server_requests_total from every HTTP service", all_services_reporting, 30)
    check(True, f"request metrics present for {have}")
    poll(
        "worker processed messages",
        lambda: any(float(r["value"][1]) > 0 for r in prom_query('worker_messages_total{result="ok"}')),
        30,
    )
    check(True, "worker acknowledged queue messages")
    ups = prom_query('up{job="sut"}')
    check(
        len(ups) >= len(SERVICES) and all(r["value"][1] == "1" for r in ups),
        f"all {len(ups)} scrape targets up",
    )
    rules = http("GET", f"{PROM}/api/v1/rules")[2]["data"]["groups"]
    n_alert_rules = sum(1 for g in rules for r in g["rules"] if r["type"] == "alerting")
    check(n_alert_rules >= 8, f"{n_alert_rules} alerting rules loaded")

    print("traces")

    def trace_services() -> set[str] | None:
        st, _, t = http("GET", f"{TEMPO}/api/traces/{trace_id}")
        if st != 200:
            return None
        s = services_in_trace(t)
        return s if {"gateway", "orders", "payments", "provider", "worker"} <= s else None

    svcs = poll(f"trace {trace_id} in Tempo spanning the async hop", trace_services, 45, 2)
    check(len(svcs) >= 4, f"trace {trace_id} spans {len(svcs)} services: {sorted(svcs)}")

    print("logs")

    def log_lines() -> int | None:
        q = f'{{service_name=~"orders|worker"}} | trace_id = "{trace_id}"'
        url = f"{LOKI}/loki/api/v1/query_range?" + urllib.parse.urlencode(
            {"query": q, "start": str(int((time.time() - 600) * 1e9)), "limit": "100"}
        )
        st, _, b = http("GET", url)
        if st != 200:
            return None
        n = sum(len(s["values"]) for s in b["data"]["result"])
        return n if n >= 2 else None

    n = poll("orders+worker logs carrying the trace id in Loki", log_lines, 45, 2)
    check(n >= 2, f"{n} log lines in Loki correlated by trace_id across orders and worker")

    return {
        "trace_id": trace_id,
        "trace_services": sorted(svcs),
        "alert_rules": n_alert_rules,
        "correlated_log_lines": n,
    }


def alert_check() -> dict[str, Any]:
    print("alerting (stop inventory → page → restart → resolve)")
    http("DELETE", f"{SINK}/alerts")
    stop = threading.Event()

    def traffic() -> None:
        while not stop.is_set():
            with contextlib.suppress(Exception):  # background load; errors expected
                http("GET", f"{GATEWAY}/api/products", timeout=3)
            time.sleep(0.1)

    t = threading.Thread(target=traffic, daemon=True)
    t.start()
    try:
        time.sleep(5)
        subprocess.run([*COMPOSE, "stop", "inventory"], check=True, capture_output=True)
        t0 = time.monotonic()

        def fired() -> list[str] | None:
            _, _, batches = http("GET", f"{SINK}/alerts")
            names = sorted(
                {
                    a["labels"]["alertname"] + "/" + a["labels"].get("service", "")
                    for b in batches
                    for a in b["alerts"]
                    if a["status"] == "firing" and a["labels"].get("severity") == "critical"
                }
            )
            return names if any(n.startswith("TargetDown/inventory") for n in names) else None

        names = poll("critical TargetDown/inventory at webhook sink", fired, 150, 2)
        detect_s = time.monotonic() - t0
        check(True, f"page received after {detect_s:.0f}s: {names}")
        http("GET", f"{GATEWAY}/api/products")
        # products may be served from cache for up to CACHE_TTL; either way the page must fire.
        subprocess.run([*COMPOSE, "start", "inventory"], check=True, capture_output=True)
        t1 = time.monotonic()

        def resolved() -> bool:
            _, _, batches = http("GET", f"{SINK}/alerts")
            return any(
                a["status"] == "resolved"
                and a["labels"]["alertname"] == "TargetDown"
                and a["labels"].get("service") == "inventory"
                for b in batches
                for a in b["alerts"]
            )

        poll("TargetDown/inventory resolved", resolved, 180, 2)
        resolve_s = time.monotonic() - t1
        check(True, f"alert resolved {resolve_s:.0f}s after restart")
        return {
            "alerts_fired": names,
            "detect_seconds": round(detect_s, 1),
            "resolve_seconds": round(resolve_s, 1),
        }
    finally:
        stop.set()
        subprocess.run([*COMPOSE, "start", "inventory"], capture_output=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--alert", action="store_true", help="also run the stop-service alert check (~2-4 min)")
    args = ap.parse_args()
    try:
        out = flow()
        if args.alert:
            out["alert"] = alert_check()
    except CheckFailed as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1
    print(json.dumps({"result": "PASS", **out}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
