"""Run Pager against a configured system: check sources, investigate alerts, serve webhooks.

`serve` accepts Alertmanager and Grafana Alerting webhooks on POST /alerts.
Requests are only queued; investigations run one at a time on the main thread
(the hard deadline uses SIGALRM). An alert group seen again within the cooldown
is acknowledged and skipped, so a flapping alert does not pay for repeat
investigations. Reports go to <reports_dir>/<incident_id>/ and to the notify targets.
"""

from __future__ import annotations

import json
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx

from . import alerts as alert_parse
from . import notify
from .config import CodeHost, Config
from .graph import Budget
from .investigation import investigate
from .llm import ModelClient

MAX_BODY_BYTES = 1_000_000
QUEUE_MAX = 50


def model_from_config(cfg: Config) -> ModelClient:
    m = cfg.model
    if m.backend == "openai":
        from .openrouter import OpenAICompatModel

        if not m.name:
            raise ValueError("model.name is required for the openai backend")
        return OpenAICompatModel(
            m.name, m.base_url or "", api_key=m.api_key, max_tokens=m.max_tokens, timeout_s=m.timeout_s
        )
    from .llm import make_model

    return make_model(
        m.backend,
        m.name,
        m.effort,
        m.providers or None,
        max_tokens=m.max_tokens,
        allow_provider_fallbacks=m.provider_fallbacks,
    )


def budget_from_config(cfg: Config) -> Budget:
    per_request = cfg.max_cost_usd / cfg.max_llm_calls if cfg.max_cost_usd else None
    return Budget(
        max_llm_calls=cfg.max_llm_calls, max_cost_usd=cfg.max_cost_usd, max_request_cost_usd=per_request
    )


# ---- check ----------------------------------------------------------------------


def _get(url: str, auth: httpx.Auth | None = None) -> tuple[bool, str]:
    try:
        r = httpx.get(url, timeout=5, auth=auth)
    except httpx.HTTPError as e:
        return False, f"unreachable ({type(e).__name__})"
    if r.status_code != 200:  # the store's own reason, e.g. Loki's "Ingester not ready" while it starts
        reason = " ".join(r.text.split())[:120]
        return False, f"HTTP {r.status_code}" + (f": {reason}" if reason else "")
    return True, f"HTTP {r.status_code}"


def check(cfg: Config) -> list[tuple[str, bool, str]]:
    """One (source, ok, detail) per configured source. Reads only; no model call."""
    s, out = cfg.sources, []
    if s.prometheus:
        out.append(("prometheus", *_check_prometheus(s.prometheus.url, s.auth())))
    if s.loki:
        out.append(("loki", *_get(f"{s.loki.url}/ready", s.auth())))
    if s.tempo:
        out.append(("tempo", *_get(f"{s.tempo.url}/ready", s.auth())))
    if s.jaeger_url:
        out.append(("jaeger", *_get(f"{s.jaeger_url}/api/services")))
    if s.zipkin_url:
        out.append(("zipkin", *_get(f"{s.zipkin_url}/health")))
    if s.elasticsearch:
        out.append(("elasticsearch", *_check_elasticsearch(s.elasticsearch.url, s.elasticsearch.headers())))
    if s.victorialogs:
        out.append(("victorialogs", *_check_victorialogs(s.victorialogs.url, s.victorialogs.headers())))
    if s.postgres_dsn:
        out.append(("postgres", *_check_postgres(s.postgres_dsn)))
    if s.redis_url:
        out.append(("redis", *_check_redis(s.redis_url)))
    if s.kubernetes:
        out.append(("kubernetes", *_check_kubernetes(s.kubernetes.base())))
    if s.code:
        out.append(("code", *_check_code(s.code)))
    if s.runbooks_dir:
        n = len(list(Path(s.runbooks_dir).glob("*.md"))) if Path(s.runbooks_dir).is_dir() else 0
        out.append(("runbooks", n > 0, f"{n} runbooks in {s.runbooks_dir}"))
    if not out:
        out.append(("sources", False, "no sources configured; the agent would have no tools"))
    return out


def _check_postgres(dsn: str) -> tuple[bool, str]:
    import psycopg

    try:
        with psycopg.connect(dsn, connect_timeout=3) as conn:
            row = conn.execute(
                "SELECT current_user, rolsuper, rolcreaterole, rolcreatedb"
                " FROM pg_roles WHERE rolname = current_user"
            ).fetchone()
    except psycopg.Error as e:
        return False, f"cannot connect ({type(e).__name__})"
    user, superuser, createrole, createdb = row if row else ("?", False, False, False)
    if superuser or createrole or createdb:
        return False, f"connected as {user}, which has admin rights; use a read-only role"
    return True, f"connected as {user} (no admin rights; check its table grants are read-only)"


def _check_elasticsearch(url: str, headers: dict[str, str]) -> tuple[bool, str]:
    try:
        r = httpx.get(url, headers=headers, timeout=5)
    except httpx.HTTPError as e:
        return False, f"unreachable ({type(e).__name__})"
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}"
    v = (
        (r.json().get("version") or {})
        if r.headers.get("content-type", "").startswith("application/json")
        else {}
    )
    return True, f"{v.get('distribution', 'elasticsearch')} {v.get('number', '?')}"


def _check_prometheus(url: str, auth: httpx.Auth | None) -> tuple[bool, str]:
    """A real query, not build info: Mimir serves build info without a tenant but refuses queries."""
    try:
        r = httpx.get(f"{url}/api/v1/query", params={"query": "vector(1)"}, timeout=5, auth=auth)
    except httpx.HTTPError as e:
        return False, f"unreachable ({type(e).__name__})"
    if r.status_code != 200:
        return False, f"query API returned HTTP {r.status_code}: {r.text.strip()[:120]}"
    return True, "query API answered"


def _check_victorialogs(url: str, headers: dict[str, str]) -> tuple[bool, str]:
    """The query API answers with these credentials (a tiny query, not just /health)."""
    try:
        r = httpx.post(
            f"{url}/select/logsql/query", data={"query": "_time:1m | limit 1"}, headers=headers, timeout=5
        )
    except httpx.HTTPError as e:
        return False, f"unreachable ({type(e).__name__})"
    if r.status_code != 200:
        return False, f"query API returned HTTP {r.status_code}"
    return True, "query API answered"


def _check_code(host: CodeHost) -> tuple[bool, str]:
    """Every configured repository is readable with the configured token."""
    from urllib.parse import quote

    repos = sorted({ref.repo for ref in host.services.values()})
    for repo in repos:
        url = {
            "github": f"{host.url}/repos/{repo}",
            "gitlab": f"{host.url}/api/v4/projects/{quote(repo, safe='')}",
            "gitea": f"{host.url}/api/v1/repos/{repo}",
        }[host.provider]
        try:
            r = httpx.get(url, headers=host.headers(), timeout=5)
        except httpx.HTTPError as e:
            return False, f"{host.provider} unreachable ({type(e).__name__})"
        if r.status_code != 200:
            return False, f"{repo}: HTTP {r.status_code} (missing, or the token cannot read it)"
    n = len(repos)
    return True, f"{host.provider}: {n} {'repository' if n == 1 else 'repositories'} readable"


def _check_kubernetes(base: list[str]) -> tuple[bool, str]:
    """Can read pods and logs; cannot create, update, delete or read Secrets."""
    import subprocess

    def can(*args: str) -> str:
        try:
            p = subprocess.run([*base, "auth", "can-i", *args], capture_output=True, text=True, timeout=15)
        except FileNotFoundError:
            return "kubectl not found on PATH"
        except (OSError, subprocess.TimeoutExpired) as e:
            return f"error {type(e).__name__}"
        return (p.stdout or p.stderr).strip().splitlines()[0] if (p.stdout or p.stderr).strip() else "?"

    if (reads := can("list", "pods", "--all-namespaces")) != "yes":
        return False, f"cannot list pods ({reads})"
    writes = [
        v
        for v in ("create pods", "delete pods", "patch deployments", "get secrets")
        if can(*v.split()) == "yes"
    ]
    if writes:
        return False, f"credentials can {', '.join(writes)}; use the read-only role (deploy/kubernetes)"
    return True, "can read pods; cannot write or read Secrets"


def _check_redis(url: str) -> tuple[bool, str]:
    import redis

    try:
        client = redis.Redis.from_url(url, socket_timeout=3, decode_responses=True)
        client.ping()
    except redis.RedisError as e:
        return False, f"cannot connect ({type(e).__name__})"
    try:
        who = client.execute_command("ACL", "WHOAMI")
    except redis.ResponseError:
        return True, "connected as a restricted user (it may not even run ACL WHOAMI)"
    if who == "default":
        return True, "connected as the default user; a read-only ACL user is safer"
    return True, f"connected as {who}"


# ---- investigate --------------------------------------------------------------------


def run_one(
    cfg: Config,
    alerts: list[dict[str, Any]],
    incident_id: str,
    model: ModelClient,
    reports_dir: Path,
    link_base: str | None = None,
) -> dict[str, Any]:
    """Investigate one alert group, write its files, notify; return a short summary."""
    out = reports_dir / incident_id
    state = investigate(
        alerts,
        out,
        incident_id,
        model,
        budget=budget_from_config(cfg),
        deadline_s=cfg.deadline_s,
        config=cfg,
    )
    report = state["report"]
    (out / "alerts.json").write_text(json.dumps(alerts, indent=2))
    (out / "report.md").write_text(notify.markdown(incident_id, state["status"], report, alerts))
    link = f"{link_base}/reports/{incident_id}" if link_base else None
    delivered = notify.deliver(
        cfg.notify, incident_id=incident_id, status=state["status"], report=report, alerts=alerts, link=link
    )
    return {
        "incident_id": incident_id,
        "status": state["status"],
        "root_cause": report["root_cause"] if report else None,
        "remediation": report["remediation"] if report else None,
        "cost_usd": state["usage"]["cost_usd"],
        "llm_calls": state["usage"]["llm_calls"],
        "notified": delivered,
        "dir": str(out),
    }


def incident_id_for(alerts: list[dict[str, Any]]) -> str:
    return f"{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{alert_parse.group_key(alerts)[:8]}"


# ---- serve ------------------------------------------------------------------------


class Intake:
    """Thread-safe queue of alert groups with a per-group cooldown."""

    def __init__(self, cooldown_s: float, clock: Any = time.monotonic) -> None:
        self.cooldown_s, self.clock = cooldown_s, clock
        self.items: queue.Queue[list[dict[str, Any]]] = queue.Queue(maxsize=QUEUE_MAX)
        self.last: dict[str, float] = {}
        self.lock = threading.Lock()

    def offer(self, alerts: list[dict[str, Any]]) -> str:
        """'queued', 'duplicate' (within cooldown), 'empty' (nothing firing) or 'full'."""
        if not alerts:
            return "empty"
        key, now = alert_parse.group_key(alerts), self.clock()
        with self.lock:
            seen = self.last.get(key)
            if seen is not None and now - seen < self.cooldown_s:
                return "duplicate"
            try:
                self.items.put_nowait(alerts)
            except queue.Full:
                return "full"
            self.last[key] = now
        return "queued"


def make_handler(
    intake: Intake, reports_dir: Path, token: str | None = None, pagerduty_secret: str | None = None
) -> type[BaseHTTPRequestHandler]:
    import hmac

    def authorized(headers: Any) -> bool:
        if not token:
            return True
        given = (
            headers.get("X-Pager-Token") or headers.get("Authorization", "").removeprefix("Bearer ").strip()
        )
        return hmac.compare_digest(given.encode(), token.encode())

    class Handler(BaseHTTPRequestHandler):
        server_version = "pager"

        def log_message(self, fmt: str, *args: Any) -> None:  # quiet; the main loop logs outcomes
            return

        def _send(self, code: int, body: str, ctype: str = "application/json") -> None:
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            if self.path == "/healthz":
                return self._send(200, json.dumps({"ok": True, "queued": intake.items.qsize()}))
            if self.path.startswith("/reports/") and not authorized(self.headers):
                return self._send(401, json.dumps({"error": "missing or wrong token"}))
            if self.path.startswith("/reports/"):
                name = self.path.removeprefix("/reports/")
                if name.replace("-", "").isalnum():
                    path = reports_dir / name / "report.md"
                    if path.is_file():
                        return self._send(200, path.read_text(), "text/markdown; charset=utf-8")
            return self._send(404, json.dumps({"error": "not found"}))

        def do_POST(self) -> None:
            source = "alertmanager" if self.path == "/alerts" else self.path.removeprefix("/alerts/")
            parser = alert_parse.PARSERS.get(source)
            if parser is None:
                return self._send(404, json.dumps({"error": "not found"}))
            size = int(self.headers.get("Content-Length") or 0)
            if size <= 0 or size > MAX_BODY_BYTES:
                return self._send(413, json.dumps({"error": "body missing or too large"}))
            raw = self.rfile.read(size)
            if source == "pagerduty" and pagerduty_secret:
                if not alert_parse.verify_pagerduty(
                    raw, self.headers.get("X-PagerDuty-Signature"), pagerduty_secret
                ):
                    return self._send(401, json.dumps({"error": "bad PagerDuty signature"}))
            elif not authorized(self.headers):
                return self._send(401, json.dumps({"error": "missing or wrong token"}))
            try:
                firing = parser(json.loads(raw))
            except (ValueError, alert_parse.AlertError) as e:
                return self._send(400, json.dumps({"error": str(e)[:300]}))
            outcome = intake.offer(firing)
            code = 503 if outcome == "full" else 202
            return self._send(code, json.dumps({"result": outcome, "alerts": len(firing)}))

    return Handler


def serve(cfg: Config, model: ModelClient, log: Any = print, stop: threading.Event | None = None) -> None:
    reports_dir = Path(cfg.server.reports_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)
    intake = Intake(cfg.server.cooldown_s)
    httpd = ThreadingHTTPServer(
        (cfg.server.host, cfg.server.port),
        make_handler(intake, reports_dir, cfg.server.token, cfg.server.pagerduty_secret),
    )
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    log(f"pager listening on http://{cfg.server.host}:{cfg.server.port} (POST /alerts)")
    stop = stop or threading.Event()
    try:
        while not stop.is_set():
            try:
                group = intake.items.get(timeout=0.5)
            except queue.Empty:
                continue
            iid = incident_id_for(group)
            log(f"investigating {iid}: {', '.join(a['labels'].get('alertname', '?') for a in group)}")
            try:
                base = f"http://{cfg.server.host}:{cfg.server.port}"
                result = run_one(cfg, group, iid, model, reports_dir, link_base=base)
            except Exception as e:  # noqa: BLE001 - one failed investigation must not stop the server
                log(f"{iid} failed: {type(e).__name__}: {str(e)[:200]}")
                continue
            log(
                json.dumps(
                    {k: result[k] for k in ("incident_id", "status", "root_cause", "cost_usd", "notified")}
                )
            )
    finally:
        httpd.shutdown()
