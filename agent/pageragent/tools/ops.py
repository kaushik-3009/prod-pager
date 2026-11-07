"""Read-only operational tools: deploys/flags, Postgres activity, docker, Prometheus, runbooks.

Every tool only reads. Postgres is reached through the pager_ro role, docker through
its CLI (ps/inspect/stats), metrics through Prometheus HTTP, and runbooks from disk.
Dependencies are injectable so tests can run without a live stack.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import psycopg

from pageragent.tools.base import Endpoints, Tool, ToolResult

AGENT_DSN = "postgresql://pager_ro:pager_ro@127.0.0.1:5432/shop"
CMD_TIMEOUT_S = 10
HTTP_TIMEOUT_S = 10
MAX_CONTAINERS = 3

PgConnect = Callable[[], Any]
Run = Callable[[Sequence[str]], str]

DEPENDENCIES: dict[str, list[str]] = {
    "gateway": ["auth", "orders", "inventory"],
    "auth": ["redis", "postgres"],
    "orders": ["inventory", "payments", "postgres", "redis"],
    "inventory": ["postgres", "redis"],
    "payments": ["provider", "postgres"],
    "worker": ["redis", "notifications"],
    "notifications": ["provider"],
    "provider": [],
    "provider-b": [],
}
INFRA_SERVICES = ["redis", "postgres"]

PROM_UP = 'up{job="sut"}'
PROM_ERR = "service:http_error_ratio:rate30s"
PROM_RPS = "service:http_requests:rate30s"
PROM_P99 = (
    "histogram_quantile(0.99, sum by (service, le) (rate(http_server_request_duration_seconds_bucket[1m])))"
)
PROM_EDGE = 'probe_success{job="edge-probe"}'

SERVICE_RE = re.compile(r"[a-z0-9-]+")
ENV_KEEP_RE = re.compile(
    r"(SERVICE_VERSION|ROLE|LOG_LEVEL|.*_URL|.*_TIMEOUT.*|.*_LIMIT.*|.*RETRIES.*|GOMEMLIMIT)"
)
ENV_DENY_WORDS = ("PASS", "SECRET", "TOKEN", "KEY")
URL_CREDS_RE = re.compile(r"(://[^/:@\s]+:)[^@\s/]*@")

DEPLOYS_SQL = """
SELECT service, previous_version, version, actor, message, config, ts
FROM ops.deploys
WHERE ts >= now() - make_interval(mins => %s)
ORDER BY ts DESC
LIMIT 200
"""
FLAG_EVENTS_SQL = """
SELECT name, enabled, actor, ts
FROM ops.flag_events
WHERE ts >= now() - make_interval(mins => %s)
ORDER BY ts DESC
LIMIT 200
"""
FLAGS_SQL = "SELECT name, enabled, updated_at, updated_by FROM ops.flags ORDER BY name"
ACTIVITY_GROUPS_SQL = """
SELECT coalesce(application_name, '') AS app, coalesce(state, '-') AS state,
       coalesce(wait_event_type, '-') AS wait_type, count(*) AS n
FROM pg_stat_activity
WHERE pid <> pg_backend_pid() AND backend_type = 'client backend'
GROUP BY 1, 2, 3
ORDER BY n DESC, 1, 2, 3
"""
ACTIVITY_LONGEST_SQL = """
SELECT pid, coalesce(application_name, ''), coalesce(state, '-'), wait_event_type, wait_event,
       extract(epoch FROM now() - query_start)::float8, query
FROM pg_stat_activity
WHERE pid <> pg_backend_pid() AND backend_type = 'client backend'
  AND state IS NOT NULL AND state <> 'idle' AND query_start IS NOT NULL
ORDER BY query_start ASC
LIMIT 10
"""
ACTIVITY_COUNT_SQL = """
SELECT count(*) FROM pg_stat_activity
WHERE pid <> pg_backend_pid() AND backend_type = 'client backend'
"""
MAX_CONN_SQL = "SELECT current_setting('max_connections')"
BLOCKED_SQL = "SELECT count(DISTINCT pid) FROM pg_locks WHERE NOT granted"


def _default_connect() -> Any:
    return psycopg.connect(AGENT_DSN, connect_timeout=3)


def _default_run(argv: Sequence[str]) -> str:
    try:
        proc = subprocess.run(list(argv), capture_output=True, text=True, timeout=CMD_TIMEOUT_S, check=False)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"{argv[0]} timed out after {CMD_TIMEOUT_S}s") from e
    if proc.returncode != 0:
        raise RuntimeError(f"{argv[0]} exited {proc.returncode}: {proc.stderr.strip()[:300]}")
    return proc.stdout


def _with_conn[T](pg_connect: PgConnect, fn: Callable[[Any], T]) -> T:
    with pg_connect() as conn:
        return fn(conn)


def _rows(conn: Any, sql: str, params: Sequence[Any] = ()) -> list[tuple[Any, ...]]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())


def _ts(value: Any) -> str:
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%SZ")
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return "-" if value is None else str(value)


def _compact(value: Any, limit: int) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _one_line(text: str, limit: int) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[:limit]


def _fmt_bytes(n: int) -> str:
    if not n:
        return "unlimited"
    if n >= 1 << 30:
        return f"{n / (1 << 30):.2f} GiB"
    return f"{n / (1 << 20):.0f} MiB"


def _compose_lines(run: Run, project: str, service: str, fmt: str) -> list[str]:
    out = run(
        [
            "docker",
            "ps",
            "-a",
            "--filter",
            f"label=com.docker.compose.project={project}",
            "--filter",
            f"label=com.docker.compose.service={service}",
            "--format",
            fmt,
        ]
    )
    return [line.strip() for line in out.splitlines() if line.strip()]


def _name_lines(run: Run, name: str) -> list[str]:
    out = run(["docker", "ps", "-a", "--filter", f"name=^{name}$", "--format", "{{.ID}}"])
    return [line.strip() for line in out.splitlines() if line.strip()]


def _infra_state(run: Run, project: str, service: str) -> str:
    try:
        lines = _compose_lines(run, project, service, "{{.State}}")
    except RuntimeError:
        return "unknown"
    return lines[0] if lines else "absent"


def _docker_stats(run: Run, cid: str) -> str:
    try:
        out = run(["docker", "stats", "--no-stream", "--format", "json", cid])
        first = next(line for line in out.splitlines() if line.strip())
        data: dict[str, Any] = json.loads(first)
    except (RuntimeError, ValueError, StopIteration) as e:
        return f"unavailable ({type(e).__name__}: {str(e)[:120]})"
    return f"cpu={data.get('CPUPerc')} mem={data.get('MemUsage')} ({data.get('MemPerc')})"


def _describe_container(info: dict[str, Any], stats: str) -> list[str]:
    state: dict[str, Any] = info.get("State") or {}
    cfg: dict[str, Any] = info.get("Config") or {}
    host: dict[str, Any] = info.get("HostConfig") or {}
    netsettings: dict[str, Any] = info.get("NetworkSettings") or {}
    networks: dict[str, Any] = netsettings.get("Networks") or {}

    nano = int(host.get("NanoCpus") or 0)
    quota = int(host.get("CpuQuota") or 0)
    period = int(host.get("CpuPeriod") or 0)
    if nano:
        cpus = f"{nano / 1e9:g}"
    elif quota and period:
        cpus = f"{quota / period:g}"
    else:
        cpus = "unlimited"

    ulimits = ", ".join(f"{u.get('Name')}={u.get('Soft')}/{u.get('Hard')}" for u in host.get("Ulimits") or [])
    nets = "; ".join(
        f"{name} aliases={','.join(net.get('Aliases') or []) or '-'}" for name, net in networks.items()
    )

    env_lines: list[str] = []
    for entry in cfg.get("Env") or []:
        key, _, value = str(entry).partition("=")
        if not ENV_KEEP_RE.fullmatch(key):
            continue
        if any(word in key.upper() for word in ENV_DENY_WORDS):
            continue
        env_lines.append(f"  {key}={URL_CREDS_RE.sub(r'\1***@', value)}")

    labels = {k: v for k, v in (cfg.get("Labels") or {}).items() if not k.startswith("com.docker.")}

    lines = [
        f"name: {str(info.get('Name', '')).lstrip('/')}",
        f"image: {cfg.get('Image') or info.get('Image')}",
        (
            f"state: status={state.get('Status')} running={state.get('Running')} "
            f"restarting={state.get('Restarting')} oom_killed={state.get('OOMKilled')} "
            f"exit_code={state.get('ExitCode')} started_at={state.get('StartedAt')} "
            f"restart_count={info.get('RestartCount')}"
        ),
        f"stats: {stats}",
        f"memory_limit: {_fmt_bytes(int(host.get('Memory') or 0))}",
        f"cpus: {cpus} (NanoCpus={nano} CpuQuota={quota} CpuPeriod={period})",
        f"ulimits: {ulimits or '-'}",
        f"networks: {nets or '-'}",
        "env:" if env_lines else "env: -",
        *env_lines,
        "labels:" if labels else "labels: -",
        *(f"  {k}={v}" for k, v in sorted(labels.items())),
    ]
    return lines


def _load_prom(http: httpx.Client, base: str, query: str) -> dict[str, float]:
    resp = http.get(f"{base.rstrip('/')}/api/v1/query", params={"query": query})
    resp.raise_for_status()
    body: dict[str, Any] = resp.json()
    if body.get("status") != "success":
        raise RuntimeError(f"prometheus query failed: {body.get('error', 'unknown error')}")
    out: dict[str, float] = {}
    for item in body["data"]["result"]:
        metric: dict[str, str] = item.get("metric") or {}
        svc = metric.get("service") or metric.get("instance") or "?"
        out[svc] = float(item["value"][1])
    return out


def _value(series: dict[str, float], svc: str) -> float | None:
    v = series.get(svc)
    return None if v is None or math.isnan(v) else v


def _first_heading(text: str, fallback: str) -> str:
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            return line.lstrip().lstrip("#").strip()
    return fallback


def _runbook_files(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted(p for p in root.glob("*.md") if p.is_file())


def make_tools(
    ep: Endpoints,
    *,
    pg_connect: PgConnect | None = None,
    run: Run | None = None,
    http: httpx.Client | None = None,
) -> list[Tool]:
    connect: PgConnect = pg_connect or _default_connect
    docker: Run = run or _default_run
    client: httpx.Client = http or httpx.Client(timeout=HTTP_TIMEOUT_S)
    runbooks = Path(ep.runbooks_dir)

    def recent_changes(minutes: int = 60) -> ToolResult:
        if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 1440:
            return ToolResult(text="minutes must be an integer in 1..1440", ok=False)

        def fetch(conn: Any) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]]]:
            return _rows(conn, DEPLOYS_SQL, (minutes,)), _rows(conn, FLAG_EVENTS_SQL, (minutes,))

        deploys, flags = _with_conn(connect, fetch)
        events: list[tuple[Any, str]] = []
        for service, prev, version, actor, message, config, ts in deploys:
            cfg = f"  config={_compact(config, 160)}" if config else ""
            line = f"{_ts(ts)}  deploy  {service}  {prev or '?'}->{version} by {actor}: {message}{cfg}"
            events.append((ts, line))
        for name, enabled, actor, ts in flags:
            events.append((ts, f"{_ts(ts)}  flag  {name}={str(enabled).lower()} by {actor}"))
        if not events:
            return ToolResult(text=f"no deploys or flag changes in the last {minutes} min")
        events.sort(key=lambda e: e[0], reverse=True)
        head = f"last {minutes} min: {len(deploys)} deploys, {len(flags)} flag events (newest first)"
        return ToolResult(text="\n".join([head, *(line for _, line in events)]))

    def feature_flags() -> ToolResult:
        rows = _with_conn(connect, lambda conn: _rows(conn, FLAGS_SQL))
        if not rows:
            return ToolResult(text="no feature flags defined")
        lines = ["name enabled updated_at updated_by"]
        for name, enabled, updated_at, updated_by in rows:
            lines.append(f"{name} {str(enabled).lower()} {_ts(updated_at)} {updated_by or '-'}")
        return ToolResult(text="\n".join(lines))

    def db_activity() -> ToolResult:
        def fetch(conn: Any) -> tuple[Any, ...]:
            groups = _rows(conn, ACTIVITY_GROUPS_SQL)
            longest = _rows(conn, ACTIVITY_LONGEST_SQL)
            total = _rows(conn, ACTIVITY_COUNT_SQL)[0][0]
            max_conn = _rows(conn, MAX_CONN_SQL)[0][0]
            blocked = _rows(conn, BLOCKED_SQL)[0][0]
            return groups, longest, total, max_conn, blocked

        groups, longest, total, max_conn, blocked = _with_conn(connect, fetch)
        lines = [
            f"connections: {total} client backends (excluding this agent) of max_connections {max_conn}",
            f"blocked: {blocked} pids waiting on locks (pg_locks not granted)",
            "by application / state / wait_event_type:",
            f"  {'app':<20} {'state':<24} {'wait_type':<12} count",
        ]
        for app, state, wait_type, n in groups:
            lines.append(f"  {app or '-':<20} {state:<24} {wait_type:<12} {n}")
        lines.append("longest non-idle queries:")
        lines.append("  pid app state wait_event_type/wait_event duration_s query")
        if not longest:
            lines.append("  (none)")
        for pid, app, state, wait_type, wait_event, dur, query in longest:
            wait = f"{wait_type or '-'}/{wait_event or '-'}"
            dur_s = "-" if dur is None else f"{float(dur):.1f}"
            lines.append(f"  {pid} {app or '-'} {state} {wait} {dur_s} {_one_line(str(query or ''), 200)}")
        return ToolResult(text="\n".join(lines))

    def container_describe(service: str) -> ToolResult:
        if not isinstance(service, str) or not SERVICE_RE.fullmatch(service):
            return ToolResult(
                text=f"invalid service name {service!r}: use lowercase letters, digits, '-'", ok=False
            )
        ids = _compose_lines(docker, ep.compose_project, service, "{{.ID}}")
        source = f"compose project {ep.compose_project}"
        if not ids:
            ids = _name_lines(docker, service)
            source = f"container named {service}"
        if not ids:
            return ToolResult(
                text=f"no container for service {service!r} (compose project {ep.compose_project} or name)",
                ok=False,
            )
        blocks: list[str] = [f"service {service} ({source}, {len(ids)} found)"]
        for cid in ids[:MAX_CONTAINERS]:
            info_list: list[dict[str, Any]] = json.loads(docker(["docker", "inspect", cid]))
            stats = _docker_stats(docker, cid)
            blocks.extend(_describe_container(info_list[0], stats))
        if len(ids) > MAX_CONTAINERS:
            blocks.append(f"...{len(ids) - MAX_CONTAINERS} more containers not shown")
        return ToolResult(text="\n".join(blocks))

    def list_containers() -> ToolResult:
        out = docker(["docker", "ps", "-a", "--format", "json"])
        rows: list[tuple[str, str, str]] = []
        for line in out.splitlines():
            if not line.strip():
                continue
            item: dict[str, Any] = json.loads(line)
            rows.append((str(item.get("Names", "")), str(item.get("Image", "")), str(item.get("Status", ""))))
        if not rows:
            return ToolResult(text="no containers")
        rows.sort()
        lines = ["name image status"]
        lines.extend(f"{name} {image} {status}" for name, image, status in rows)
        return ToolResult(text="\n".join(lines))

    def dependency_health() -> ToolResult:
        base = ep.prometheus
        up = _load_prom(client, base, PROM_UP)
        err = _load_prom(client, base, PROM_ERR)
        rps = _load_prom(client, base, PROM_RPS)
        p99 = _load_prom(client, base, PROM_P99)
        edge = _load_prom(client, base, PROM_EDGE)

        header = f"  {'service':<14}{'up':<10}{'rps':>8}{'err%':>8}{'p99ms':>9}  {'edge':<5}  deps"
        lines = ["legend: '!' marks err>5%, p99>500ms, up=0 or container not running", header]
        for svc in [*DEPENDENCIES, *INFRA_SERVICES]:
            deps = ", ".join(DEPENDENCIES.get(svc, [])) or "-"
            if svc in INFRA_SERVICES:
                state = _infra_state(docker, ep.compose_project, svc)
                flagged = state != "running"
                up_s = state
                rps_s = err_s = p99_s = "-"
            else:
                up_v = _value(up, svc)
                rps_v = _value(rps, svc)
                err_v = _value(err, svc)
                if err_v is None and rps_v:
                    # The ratio rule has no series until a 5xx is seen: traffic with no 5xx is 0%.
                    err_v = 0.0
                p99_v = _value(p99, svc)
                flagged = (
                    (up_v is not None and up_v == 0)
                    or (err_v is not None and err_v * 100 > 5)
                    or (p99_v is not None and p99_v * 1000 > 500)
                )
                up_s = "-" if up_v is None else str(int(up_v))
                rps_s = "-" if rps_v is None else f"{rps_v:.1f}"
                err_s = "-" if err_v is None else f"{err_v * 100:.1f}"
                p99_s = "-" if p99_v is None else f"{p99_v * 1000:.0f}"
            edge_v = _value(edge, svc)
            edge_s = "-" if edge_v is None else str(int(edge_v))
            mark = "!" if flagged else " "
            lines.append(f"{mark} {svc:<14}{up_s:<10}{rps_s:>8}{err_s:>8}{p99_s:>9}  {edge_s:<5}  {deps}")
        return ToolResult(text="\n".join(lines))

    def runbook_search(query: str) -> ToolResult:
        words = [w for w in str(query).lower().split() if w]
        if not words:
            return ToolResult(text="query is empty", ok=False)
        files = _runbook_files(runbooks)
        if not files:
            return ToolResult(text=f"no runbooks available (directory {ep.runbooks_dir} is missing or empty)")
        scored: list[tuple[int, str, str, str]] = []
        for path in files:
            text = path.read_text(encoding="utf-8", errors="replace")
            score = sum((path.name + "\n" + text).lower().count(w) for w in words)
            if score == 0:
                continue
            match = next(
                (ln.strip() for ln in text.splitlines() if any(w in ln.lower() for w in words)),
                "(matched filename)",
            )
            scored.append((score, path.name, _first_heading(text, path.stem), match[:200]))
        if not scored:
            return ToolResult(text=f"no runbook matches {query!r} ({len(files)} searched)")
        scored.sort(key=lambda s: (-s[0], s[1]))
        lines: list[str] = []
        for _, name, heading, match in scored[:5]:
            lines.append(f"{name}: {heading}")
            lines.append(f"    {match}")
        return ToolResult(text="\n".join(lines))

    def runbook_read(name: str) -> ToolResult:
        if not isinstance(name, str) or not name or any(bad in name for bad in ("/", "\\", "..", "\x00")):
            return ToolResult(text=f"invalid runbook name {name!r}", ok=False)
        fname = name if name.endswith(".md") else f"{name}.md"
        path = runbooks / fname
        if not path.is_file() or path.resolve().parent != runbooks.resolve():
            return ToolResult(text=f"no runbook named {fname}", ok=False)
        return ToolResult(text=path.read_text(encoding="utf-8", errors="replace"))

    empty_schema: dict[str, Any] = {"type": "object", "properties": {}, "additionalProperties": False}
    return [
        Tool(
            name="recent_changes",
            description=(
                "Deploys and feature-flag changes in the last N minutes, newest first. Check this first "
                "when an alert starts: a deploy or flag flip right before the symptoms is the usual cause."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "minutes": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 1440,
                        "default": 60,
                        "description": "Look-back window in minutes (1-1440).",
                    }
                },
                "additionalProperties": False,
            },
            fn=recent_changes,
        ),
        Tool(
            name="feature_flags",
            description=(
                "Current feature flag states (name, enabled, last updated time and actor). Use to see "
                "whether a flag is gating the affected code path."
            ),
            input_schema=empty_schema,
            fn=feature_flags,
        ),
        Tool(
            name="db_activity",
            description=(
                "Postgres connection and query activity: connections vs max_connections, counts by "
                "application/state/wait event, longest non-idle queries, and sessions blocked on locks. "
                "Use for saturation, lock pileups and slow-query incidents."
            ),
            input_schema=empty_schema,
            fn=db_activity,
        ),
        Tool(
            name="container_describe",
            description=(
                "Configuration and live resource use of one service's container: state and restart "
                "count, OOM/exit status, memory and CPU limits, ulimits, networks, selected env settings "
                "(secrets never shown) and labels, plus current CPU and memory from docker stats."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "service": {
                        "type": "string",
                        "pattern": "^[a-z0-9-]+$",
                        "description": "Compose service name, e.g. gateway or orders.",
                    }
                },
                "required": ["service"],
                "additionalProperties": False,
            },
            fn=container_describe,
        ),
        Tool(
            name="list_containers",
            description=(
                "All docker containers on the host (including non-compose jobs and stopped ones) with "
                "name, image and status. Use to spot crash loops, exited jobs or unexpected containers."
            ),
            input_schema=empty_schema,
            fn=list_containers,
        ),
        Tool(
            name="dependency_health",
            description=(
                "Per-service health table from the service graph: up, requests/s, error %, p99 latency, "
                "edge probe, and dependencies; redis and postgres show container state. Rows marked '!' "
                "are unhealthy. Use to find which dependency is the root of a failing service."
            ),
            input_schema=empty_schema,
            fn=dependency_health,
        ),
        Tool(
            name="runbook_search",
            description=(
                "Keyword search over the on-call runbooks. Returns up to 5 matches with the runbook "
                "file name, its first heading and a matching line. Use it to find the procedure for "
                "the alert in hand."
            ),
            input_schema={
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Keywords to search for."}},
                "required": ["query"],
                "additionalProperties": False,
            },
            fn=runbook_search,
        ),
        Tool(
            name="runbook_read",
            description=(
                "Full text of one runbook by file name (with or without .md). Use after runbook_search "
                "to get the steps to follow."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Runbook name, e.g. ErrorBudgetBurnFast.md."}
                },
                "required": ["name"],
                "additionalProperties": False,
            },
            fn=runbook_read,
        ),
    ]
