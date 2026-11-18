"""Control and observe the running stack: reset, health gate, alerts, load."""

from __future__ import annotations

import random
import signal
import subprocess
import time
import urllib.request
from dataclasses import dataclass
from typing import Any

import psycopg
import redis

from . import certs, deploys, sh

PROM = "http://localhost:9090"
SINK = "http://localhost:8099"
PROVIDER_CTL = "http://localhost:9001"
REDIS_URL = "redis://localhost:6379/0"  # not published; reached via docker exec (see redis_cli)
NETWORK = f"{sh.PROJECT}_default"

# Containers the chaos library may start; reset removes them.
CHAOS_CONTAINERS = ["log-compactor", "reporting-batch"]
# DB application_names used by chaos sessions; reset terminates them.
CHAOS_DB_APPS = ["ops-reconcile-job", "legacy-metrics-exporter", "bi-dashboard-refresh"]
BASELINE_PROVIDER = {"latency_ms": 40, "error_rate": 0.0, "status_code": 503}
# The backends the investigator reads. A backend that restarts mid-incident hides
# evidence (E24: Tempo OOM-looped), so the gate requires them stable and ready.
BACKENDS = ("prometheus", "loki", "tempo")
BACKEND_READY = {"loki": "http://localhost:3100/ready", "tempo": "http://localhost:3200/ready"}


def prom_query(q: str) -> list[dict[str, Any]]:
    st, body = sh.http_json("GET", f"{PROM}/api/v1/query?" + sh.qs(query=q))
    if st != 200:
        raise sh.CommandError(f"prometheus query failed ({st}): {body}")
    result: list[dict[str, Any]] = body["data"]["result"]
    return result


def prom_scalar(q: str) -> float | None:
    r = prom_query(q)
    return float(r[0]["value"][1]) if r else None


def firing_alerts(severity: str | None = "critical") -> list[dict[str, Any]]:
    _, body = sh.http_json("GET", f"{PROM}/api/v1/alerts")
    return [
        a
        for a in body["data"]["alerts"]
        if a["state"] == "firing" and (severity is None or a["labels"].get("severity") == severity)
    ]


def sink_alerts() -> list[dict[str, Any]]:
    """Every alert notification received by the webhook sink, flattened."""
    _, batches = sh.http_json("GET", f"{SINK}/alerts")
    out: list[dict[str, Any]] = []
    for b in batches or []:
        out.extend(b.get("alerts", []))
    return out


def redis_cli(*args: str) -> str:
    return sh.docker("exec", sh.container("redis"), "redis-cli", *args).strip()


def provider_knobs(**knobs: Any) -> None:
    body = {**BASELINE_PROVIDER, **knobs}
    st, resp = sh.http_json("PUT", f"{PROVIDER_CTL}/", body)
    if st != 200:
        raise sh.CommandError(f"provider control failed: {st} {resp}")


def pg() -> psycopg.Connection[Any]:
    return psycopg.connect(
        deploys.PG_DSN, application_name="bench-control", connect_timeout=5, autocommit=True
    )


# ----------------------------------------------------------------- reset


def reset(log: Any = print) -> None:
    """Return the stack to a known-good baseline. Idempotent; tolerant of partial faults."""
    t0 = time.monotonic()
    # Infra-level residue first, so the recreate below starts from clean containers.
    for name in CHAOS_CONTAINERS:
        sh.docker("rm", "-f", name, check=False)
    sh.docker("unpause", sh.container("redis"), check=False)
    for svc in ("worker", "provider"):
        nets = sh.docker(
            "inspect", "-f", "{{json .NetworkSettings.Networks}}", sh.container(svc), check=False
        )
        if nets and NETWORK not in nets:
            sh.docker("network", "connect", NETWORK, sh.container(svc), check=False)
    certs.issue_provider_cert(expired=False)
    with pg() as c:
        c.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name = ANY(%s)",
            (CHAOS_DB_APPS,),
        )
        c.execute("CREATE INDEX IF NOT EXISTS orders_user_id_idx ON shop.orders (user_id, created_at DESC)")
        c.execute("DELETE FROM shop.orders WHERE id > %s", (deploys.SEED_ORDERS,))
        c.execute("TRUNCATE shop.payments")
        c.execute("UPDATE shop.inventory SET available = 1000000000, reserved = 0")
        c.execute("SELECT pg_stat_statements_reset()")
    deploys.reset_baseline()
    redis_cli("FLUSHALL")
    # Recreate app services + both providers from baseline config (clears
    # leaked memory, tmpfs spools, cgroup CPU edits, ulimits, pool state).
    services = [*deploys.APP_SERVICES, "provider", "provider-b"]
    sh.compose("up", "-d", "--no-deps", "--force-recreate", "--wait", "--wait-timeout", "120", *services)
    provider_knobs()
    reset_alerting()
    log(f"reset done in {time.monotonic() - t0:.0f}s")


def reset_alerting() -> None:
    """Drop SUT series from Prometheus, restart Alertmanager, clear the sink."""
    for match in [
        '{job="sut"}',
        '{job="edge-probe"}',  # ADR-0006; its 30m burn window must not carry over
        '{__name__=~"service:.+"}',
        '{__name__="ALERTS"}',
        '{__name__="ALERTS_FOR_STATE"}',
    ]:
        st, body = sh.http_json(
            "POST", f"{PROM}/api/v1/admin/tsdb/delete_series?" + sh.qs(**{"match[]": match})
        )
        if st not in (200, 204):
            raise sh.CommandError(f"delete_series {match}: {st} {body}")
    sh.http_json("POST", f"{PROM}/api/v1/admin/tsdb/clean_tombstones")
    sh.compose("restart", "alertmanager")
    sh.poll("prometheus firing alerts to clear", lambda: not firing_alerts(None) or None, 90, 3)
    sh.http_json("DELETE", f"{SINK}/alerts")


# ----------------------------------------------------------------- health


@dataclass
class GateResult:
    ok: bool
    waited_s: float
    reason: str


def backend_restarts() -> dict[str, int]:
    """Docker restart count of each observability backend (-1 when it cannot be read)."""
    out = {}
    for s in BACKENDS:
        try:
            out[s] = int(sh.docker("inspect", sh.container(s), "--format", "{{.RestartCount}}").strip())
        except (sh.CommandError, ValueError, subprocess.TimeoutExpired):
            out[s] = -1
    return out


def _ready(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=3) as r:
            return bool(r.status == 200)
    except OSError:
        return False


def _backend_reason(baseline: dict[str, int]) -> str:
    """Why the backends are not fit to investigate with; updates `baseline` after a restart."""
    now = backend_restarts()
    moved = sorted(s for s in BACKENDS if now.get(s) != baseline.get(s))
    baseline.update(now)
    if moved:
        return "backend restarted: " + ",".join(moved)
    if missing := sorted(s for s, url in BACKEND_READY.items() if not _ready(url)):
        return "backend not ready: " + ",".join(missing)
    return ""


def health_gate(*, stable_s: float = 30, timeout_s: float = 150) -> GateResult:
    """Wait until the system has looked healthy for `stable_s` consecutive seconds (invariant I4).

    Healthy includes the observability backends: ready, and not restarted during the window.
    """
    t0 = time.monotonic()
    healthy_since: float | None = None
    reason = "not evaluated"
    baseline = backend_restarts()
    last_problem = ""
    while time.monotonic() - t0 < timeout_s:
        reason = _backend_reason(baseline) or _unhealthy_reason()
        now = time.monotonic()
        if reason:
            healthy_since, last_problem = None, reason
        else:
            healthy_since = healthy_since or now
            if now - healthy_since >= stable_s:
                return GateResult(True, now - t0, "")
        time.sleep(5)
    if not reason and last_problem:  # healthy at the end, but not for stable_s
        reason = f"not stable for {stable_s:.0f} s; last problem: {last_problem}"
    return GateResult(False, time.monotonic() - t0, reason)


def _unhealthy_reason() -> str:
    firing = firing_alerts(None)
    if firing:
        return "firing: " + ",".join(sorted({a["labels"]["alertname"] for a in firing}))
    down = prom_query('up{job="sut"} == 0')
    if down:
        return "down: " + ",".join(r["metric"].get("service", "?") for r in down)
    rps = prom_scalar('sum(rate(http_server_requests_total{service="gateway"}[30s]))')
    if not rps or rps < 1:
        return f"no traffic at gateway (rps={rps})"
    err = prom_scalar('service:http_error_ratio:rate30s{service="gateway"}') or 0.0
    if err > 0.01:
        return f"gateway 5xx ratio {err:.3f}"
    slow = prom_scalar('service:http_slow_ratio:rate30s{service="gateway"}') or 0.0
    if slow > 0.02:
        return f"gateway slow ratio {slow:.3f}"
    return ""


# ----------------------------------------------------------------- load


@dataclass(frozen=True)
class LoadProfile:
    name: str
    rate: int

    @staticmethod
    def sample(rng: random.Random) -> LoadProfile:
        return rng.choice([LoadProfile("low", 12), LoadProfile("medium", 20), LoadProfile("high", 28)])


class Load:
    """A k6 process generating background traffic for the life of an incident."""

    def __init__(self, profile: LoadProfile, log_path: Any) -> None:
        self.profile = profile
        self._log = open(log_path, "w")  # noqa: SIM115 - closed in stop()
        self._p = subprocess.Popen(
            [
                "k6",
                "run",
                "-q",
                "-e",
                f"RATE={profile.rate}",
                "-e",
                "DURATION=60m",
                str(sh.ROOT / "loadgen" / "shop.js"),
            ],
            stdout=self._log,
            stderr=subprocess.STDOUT,
        )

    def alive(self) -> bool:
        return self._p.poll() is None

    def stop(self) -> None:
        if self._p.poll() is None:
            self._p.send_signal(signal.SIGINT)
            try:
                self._p.wait(15)
            except subprocess.TimeoutExpired:
                self._p.kill()
        self._log.close()


def redis_client() -> redis.Redis[str]:
    """Direct Redis connection via the published port (bench-only)."""
    return redis.Redis.from_url("redis://localhost:6379/0", socket_timeout=5, decode_responses=True)
