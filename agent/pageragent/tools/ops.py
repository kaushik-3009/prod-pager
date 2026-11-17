"""Read-only operational tools: deploys/flags, Postgres activity, docker, service health, runbooks.

Postgres is reached through the pager_ro role, docker through its CLI
(ps/inspect/stats), metrics through Prometheus, and runbooks from disk. The
connectors are injectable so tests run without a live stack.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

import httpx
import psycopg

from pageragent.tools.base import (
    HTTP_TIMEOUT_S,
    Endpoints,
    Tool,
    ToolError,
    ToolResult,
    check_service,
    prometheus,
)

AGENT_DSN = "postgresql://pager_ro:pager_ro@127.0.0.1:5432/shop"
CMD_TIMEOUT_S = 10
MAX_CONTAINERS = 3

PgConnect = Callable[[], Any]
Run = Callable[[Sequence[str]], str]

# The lab's call graph, in display order. Datastores come last and are checked by container state.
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
    "redis": [],
    "postgres": [],
}
DATASTORES = ("redis", "postgres")

PROM_UP = 'up{job="sut"}'
PROM_ERR = "service:http_error_ratio:rate30s"
PROM_RPS = "service:http_requests:rate30s"
PROM_P99 = (
    "histogram_quantile(0.99, sum by (service, le) (rate(http_server_request_duration_seconds_bucket[1m])))"
)
PROM_EDGE = 'probe_success{job="edge-probe"}'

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
    body = prometheus(http, base, "/api/v1/query", {"query": query})
    out: dict[str, float] = {}
    for item in body["data"]["result"]:
        metric: dict[str, str] = item.get("metric") or {}
        out[metric.get("service") or metric.get("instance") or "?"] = float(item["value"][1])
    return out


def _value(series: dict[str, float], svc: str) -> float | None:
    v = series.get(svc)
    return None if v is None or math.isnan(v) else v


def _first_heading(text: str, fallback: str) -> str:
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            return line.lstrip().lstrip("#").strip()
    return fallback


def recent_changes(connect: PgConnect, minutes: int = 60) -> ToolResult:
    if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 1440:
        raise ToolError("minutes must be an integer in 1..1440")
    with connect() as conn:
        deploys = _rows(conn, DEPLOYS_SQL, (minutes,))
        flags = _rows(conn, FLAG_EVENTS_SQL, (minutes,))
    events: list[tuple[Any, str]] = []
    for service, prev, version, actor, message, config, ts in deploys:
        cfg = f"  config={_compact(config, 160)}" if config else ""
        events.append(
            (ts, f"{_ts(ts)}  deploy  {service}  {prev or '?'}->{version} by {actor}: {message}{cfg}")
        )
    for name, enabled, actor, ts in flags:
        events.append((ts, f"{_ts(ts)}  flag  {name}={str(enabled).lower()} by {actor}"))
    if not events:
        return ToolResult(text=f"no deploys or flag changes in the last {minutes} min")
    events.sort(key=lambda e: e[0], reverse=True)
    head = f"last {minutes} min: {len(deploys)} deploys, {len(flags)} flag events (newest first)"
    return ToolResult(text="\n".join([head, *(line for _, line in events)]))


def feature_flags(connect: PgConnect) -> ToolResult:
    with connect() as conn:
        rows = _rows(conn, FLAGS_SQL)
    if not rows:
        return ToolResult(text="no feature flags defined")
    lines = ["name enabled updated_at updated_by"]
    for name, enabled, updated_at, updated_by in rows:
        lines.append(f"{name} {str(enabled).lower()} {_ts(updated_at)} {updated_by or '-'}")
    return ToolResult(text="\n".join(lines))


def db_activity(connect: PgConnect) -> ToolResult:
    with connect() as conn:
        groups = _rows(conn, ACTIVITY_GROUPS_SQL)
        longest = _rows(conn, ACTIVITY_LONGEST_SQL)
        total = _rows(conn, ACTIVITY_COUNT_SQL)[0][0]
        max_conn = _rows(conn, MAX_CONN_SQL)[0][0]
        blocked = _rows(conn, BLOCKED_SQL)[0][0]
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


def container_describe(docker: Run, project: str, service: str) -> ToolResult:
    check_service(service)
    ids = _compose_lines(docker, project, service, "{{.ID}}")
    source = f"compose project {project}"
    if not ids:
        ids = _name_lines(docker, service)
        source = f"container named {service}"
    if not ids:
        raise ToolError(f"no container for service {service!r} (compose project {project} or name)")
    blocks: list[str] = [f"service {service} ({source}, {len(ids)} found)"]
    for cid in ids[:MAX_CONTAINERS]:
        info: list[dict[str, Any]] = json.loads(docker(["docker", "inspect", cid]))
        blocks.extend(_describe_container(info[0], _docker_stats(docker, cid)))
    if len(ids) > MAX_CONTAINERS:
        blocks.append(f"...{len(ids) - MAX_CONTAINERS} more containers not shown")
    return ToolResult(text="\n".join(blocks))


def list_containers(docker: Run) -> ToolResult:
    rows: list[tuple[str, str, str]] = []
    for line in docker(["docker", "ps", "-a", "--format", "json"]).splitlines():
        if line.strip():
            item: dict[str, Any] = json.loads(line)
            rows.append((str(item.get("Names", "")), str(item.get("Image", "")), str(item.get("Status", ""))))
    if not rows:
        return ToolResult(text="no containers")
    rows.sort()
    return ToolResult(text="\n".join(["name image status", *(" ".join(row) for row in rows)]))


def dependency_health(http: httpx.Client, base: str, docker: Run, project: str) -> ToolResult:
    up, err, rps, p99, edge = (
        _load_prom(http, base, q) for q in (PROM_UP, PROM_ERR, PROM_RPS, PROM_P99, PROM_EDGE)
    )
    header = f"  {'service':<14}{'up':<10}{'rps':>8}{'err%':>8}{'p99ms':>9}  {'edge':<5}  deps"
    lines = ["legend: '!' marks err>5%, p99>500ms, up=0 or container not running", header]
    for svc, deps in DEPENDENCIES.items():
        if svc in DATASTORES:
            up_s = _infra_state(docker, project, svc)
            flagged = up_s != "running"
            rps_s = err_s = p99_s = "-"
        else:
            up_v, rps_v, err_v, p99_v = (_value(s, svc) for s in (up, rps, err, p99))
            if err_v is None and rps_v:
                err_v = 0.0  # the ratio rule has no series until a 5xx is seen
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
        dep_s = ", ".join(deps) or "-"
        lines.append(f"{mark} {svc:<14}{up_s:<10}{rps_s:>8}{err_s:>8}{p99_s:>9}  {edge_s:<5}  {dep_s}")
    return ToolResult(text="\n".join(lines))


def runbook_search(root: Path, query: str) -> ToolResult:
    words = [w for w in str(query).lower().split() if w]
    if not words:
        raise ToolError("query is empty")
    files = sorted(p for p in root.glob("*.md") if p.is_file()) if root.is_dir() else []
    if not files:
        return ToolResult(text=f"no runbooks available (directory {root} is missing or empty)")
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
        lines += [f"{name}: {heading}", f"    {match}"]
    return ToolResult(text="\n".join(lines))


def runbook_read(root: Path, name: str) -> ToolResult:
    if not isinstance(name, str) or not name or any(bad in name for bad in ("/", "\\", "..", "\x00")):
        raise ToolError(f"invalid runbook name {name!r}")
    fname = name if name.endswith(".md") else f"{name}.md"
    path = root / fname
    if not path.is_file() or path.resolve().parent != root.resolve():
        raise ToolError(f"no runbook named {fname}")
    return ToolResult(text=path.read_text(encoding="utf-8", errors="replace"))


_NO_INPUT: dict[str, Any] = {"type": "object", "properties": {}, "additionalProperties": False}


def _schema(name: str, spec: dict[str, Any], required: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "object", "properties": {name: spec}}
    if required:
        out["required"] = [name]
    out["additionalProperties"] = False
    return out


def make_tools(
    ep: Endpoints,
    *,
    pg_connect: PgConnect | None = None,
    run: Run | None = None,
    http: httpx.Client | None = None,
) -> list[Tool]:
    """Read-only ops tools bound to the given endpoints and connectors."""
    connect = pg_connect or _default_connect
    docker = run or _default_run
    client = http or httpx.Client(timeout=HTTP_TIMEOUT_S)
    runbooks = Path(ep.runbooks_dir)
    return [
        Tool(
            "recent_changes",
            "Deploys and feature-flag changes in the last N minutes, newest first. Check this first "
            "when an alert starts: a deploy or flag flip right before the symptoms is the usual cause.",
            _schema(
                "minutes",
                {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 1440,
                    "default": 60,
                    "description": "Look-back window in minutes (1-1440).",
                },
                required=False,
            ),
            partial(recent_changes, connect),
        ),
        Tool(
            "feature_flags",
            "Current feature flag states (name, enabled, last updated time and actor). Use to see "
            "whether a flag is gating the affected code path.",
            _NO_INPUT,
            partial(feature_flags, connect),
        ),
        Tool(
            "db_activity",
            "Postgres connection and query activity: connections vs max_connections, counts by "
            "application/state/wait event, longest non-idle queries, and sessions blocked on locks. "
            "Use for saturation, lock pileups and slow-query incidents.",
            _NO_INPUT,
            partial(db_activity, connect),
        ),
        Tool(
            "container_describe",
            "Configuration and live resource use of one service's container: state and restart "
            "count, OOM/exit status, memory and CPU limits, ulimits, networks, selected env settings "
            "(secrets never shown) and labels, plus current CPU and memory from docker stats.",
            _schema(
                "service",
                {
                    "type": "string",
                    "pattern": "^[a-z0-9-]+$",
                    "description": "Compose service name, e.g. gateway or orders.",
                },
            ),
            partial(container_describe, docker, ep.compose_project),
        ),
        Tool(
            "list_containers",
            "All docker containers on the host (including non-compose jobs and stopped ones) with "
            "name, image and status. Use to spot crash loops, exited jobs or unexpected containers.",
            _NO_INPUT,
            partial(list_containers, docker),
        ),
        Tool(
            "dependency_health",
            "Per-service health table from the service graph: up, requests/s, error %, p99 latency, "
            "edge probe, and dependencies; redis and postgres show container state. Rows marked '!' "
            "are unhealthy. Use to find which dependency is the root of a failing service.",
            _NO_INPUT,
            partial(dependency_health, client, ep.prometheus, docker, ep.compose_project),
        ),
        Tool(
            "runbook_search",
            "Keyword search over the on-call runbooks. Returns up to 5 matches with the runbook "
            "file name, its first heading and a matching line. Use it to find the procedure for "
            "the alert in hand.",
            _schema("query", {"type": "string", "description": "Keywords to search for."}),
            partial(runbook_search, runbooks),
        ),
        Tool(
            "runbook_read",
            "Full text of one runbook by file name (with or without .md). Use after runbook_search "
            "to get the steps to follow.",
            _schema("name", {"type": "string", "description": "Runbook name, e.g. ErrorBudgetBurnFast.md."}),
            partial(runbook_read, runbooks),
        ),
    ]
