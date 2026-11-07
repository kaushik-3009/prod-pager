"""Tests for the read-only ops tools, using fake Postgres, docker and Prometheus."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from pageragent.tools.base import Endpoints, Tool
from pageragent.tools.ops import PROM_P99 as P99_QUERY
from pageragent.tools.ops import make_tools

TS1 = datetime(2026, 11, 6, 12, 0, 0, tzinfo=UTC)
TS2 = datetime(2026, 11, 6, 12, 30, 0, tzinfo=UTC)


class FakeCursor:
    def __init__(self, conn: FakeConn) -> None:
        self._conn = conn
        self._rows: list[tuple[Any, ...]] = []

    def __enter__(self) -> FakeCursor:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, sql: str, params: Sequence[Any] = ()) -> None:
        self._conn.calls.append((sql, tuple(params)))
        for needle, rows in self._conn.responses:
            if needle in sql:
                self._rows = rows
                return
        raise AssertionError(f"unexpected SQL: {sql.strip()[:80]}")

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows


class FakeConn:
    def __init__(self, responses: list[tuple[str, list[tuple[Any, ...]]]]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def __enter__(self) -> FakeConn:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)


class FakeDocker:
    """Canned docker output. Each entry matches when all its keys occur in the joined argv."""

    def __init__(self, entries: list[tuple[tuple[str, ...], str | Exception]]) -> None:
        self.entries = entries
        self.calls: list[list[str]] = []

    def __call__(self, argv: Sequence[str]) -> str:
        self.calls.append(list(argv))
        joined = " ".join(argv)
        for keys, out in self.entries:
            if all(k in joined for k in keys):
                if isinstance(out, Exception):
                    raise out
                return out
        raise AssertionError(f"unexpected docker call: {joined}")


def _endpoints(runbooks: Path | str = "/nonexistent") -> Endpoints:
    return Endpoints(prometheus="http://prom.test", runbooks_dir=str(runbooks), compose_project="pager")


def _by_name(tools: list[Tool]) -> dict[str, Tool]:
    return {t.name: t for t in tools}


def _prom_handler(series: dict[str, list[dict[str, Any]]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        query = request.url.params["query"]
        for needle, result in series.items():
            if query == needle:
                body = {"status": "success", "data": {"resultType": "vector", "result": result}}
                return httpx.Response(200, json=body)
        return httpx.Response(200, json={"status": "success", "data": {"resultType": "vector", "result": []}})

    return httpx.MockTransport(handler)


def _sample(value: float, **labels: str) -> dict[str, Any]:
    return {"metric": labels, "value": [1794000000.0, str(value)]}


def test_recent_changes_merges_and_sorts_newest_first() -> None:
    conn = FakeConn(
        [
            ("FROM ops.deploys", [("gateway", "1.4.0", "1.5.0", "ci-bot", "canary", {"pct": 10}, TS1)]),
            ("FROM ops.flag_events", [("new_checkout", True, "kaushik", TS2)]),
        ]
    )
    tool = _by_name(make_tools(_endpoints(), pg_connect=lambda: conn))["recent_changes"]
    res = tool(minutes=30)
    assert res.ok
    lines = res.text.splitlines()
    assert "1 deploys, 1 flag events" in lines[0]
    assert lines[1] == "2026-11-06 12:30:00Z  flag  new_checkout=true by kaushik"
    assert (
        lines[2] == '2026-11-06 12:00:00Z  deploy  gateway  1.4.0->1.5.0 by ci-bot: canary  config={"pct":10}'
    )


def test_recent_changes_uses_bound_parameters() -> None:
    conn = FakeConn([("FROM ops.deploys", []), ("FROM ops.flag_events", [])])
    tool = _by_name(make_tools(_endpoints(), pg_connect=lambda: conn))["recent_changes"]
    res = tool(minutes=45)
    assert res.ok and "no deploys" in res.text
    assert len(conn.calls) == 2
    for sql, params in conn.calls:
        assert "make_interval(mins => %s)" in sql
        assert "45" not in sql
        assert params == (45,)


def test_recent_changes_rejects_out_of_range_minutes() -> None:
    conn = FakeConn([])
    tool = _by_name(make_tools(_endpoints(), pg_connect=lambda: conn))["recent_changes"]
    assert not tool(minutes=0).ok
    assert not tool(minutes=1441).ok
    assert not tool(minutes="60").ok  # type: ignore[arg-type]
    assert conn.calls == []


def test_feature_flags_lists_rows() -> None:
    conn = FakeConn(
        [
            (
                "FROM ops.flags",
                [("new_checkout", True, TS1, "kaushik"), ("beta", False, TS2, None)],
            )
        ]
    )
    res = _by_name(make_tools(_endpoints(), pg_connect=lambda: conn))["feature_flags"]()
    assert res.ok
    assert res.text.splitlines()[0] == "name enabled updated_at updated_by"
    assert "new_checkout true 2026-11-06 12:00:00Z kaushik" in res.text
    assert "beta false 2026-11-06 12:30:00Z -" in res.text


def test_db_activity_summary_longest_queries_and_locks() -> None:
    conn = FakeConn(
        [
            ("GROUP BY", [("orders", "active", "Lock", 3), ("auth", "idle", "Client", 7)]),
            (
                "query_start IS NOT NULL",
                [(4242, "orders", "active", "Lock", "transactionid", 12.34, "UPDATE  stock\nSET n = n - 1")],
            ),
            ("FROM pg_stat_activity", [(10,)]),
            ("current_setting", [("100",)]),
            ("NOT granted", [(2,)]),
        ]
    )
    res = _by_name(make_tools(_endpoints(), pg_connect=lambda: conn))["db_activity"]()
    assert res.ok, res.text
    assert "10 client backends (excluding this agent) of max_connections 100" in res.text
    assert "blocked: 2 pids" in res.text
    assert "orders" in res.text and "auth" in res.text
    assert "4242 orders active Lock/transactionid 12.3 UPDATE stock SET n = n - 1" in res.text


def test_db_activity_excludes_own_pid_and_background_backends() -> None:
    conn = FakeConn(
        [
            ("GROUP BY", []),
            ("query_start IS NOT NULL", []),
            ("FROM pg_stat_activity", [(0,)]),
            ("current_setting", [("100",)]),
            ("NOT granted", [(0,)]),
        ]
    )
    res = _by_name(make_tools(_endpoints(), pg_connect=lambda: conn))["db_activity"]()
    assert res.ok
    assert "(none)" in res.text
    activity_sql = [sql for sql, _ in conn.calls if "pg_stat_activity" in sql]
    assert activity_sql and all("pid <> pg_backend_pid()" in s for s in activity_sql)
    assert all("backend_type = 'client backend'" in s for s in activity_sql)


ENV_VARS = [
    "SERVICE_VERSION=1.5.0",
    "ROLE=gateway",
    "LOG_LEVEL=info",
    "ORDERS_URL=http://orders:8080",
    "PAYMENTS_TIMEOUT_MS=800",
    "DB_PASSWORD=hunter2",
    "PAYMENT_API_KEY=sk_live_abc",
    "AUTH_TOKEN_SECRET=zzz",
    "DATABASE_URL=postgres://app:topsecretpw@postgres:5432/shop",
    "GOMEMLIMIT=400MiB",
    "UNRELATED_FLAG=1",
]


def _inspect_json(**overrides: Any) -> str:
    info: dict[str, Any] = {
        "Name": "/pager-gateway-1",
        "Image": "sha256:deadbeef",
        "RestartCount": 2,
        "State": {
            "Status": "running",
            "Running": True,
            "Restarting": False,
            "OOMKilled": False,
            "ExitCode": 0,
            "StartedAt": "2026-11-06T12:00:00Z",
        },
        "Config": {
            "Image": "pager-sut:dev",
            "Env": ENV_VARS,
            "Labels": {"com.docker.compose.service": "gateway", "team": "edge"},
        },
        "HostConfig": {
            "Memory": 536870912,
            "NanoCpus": 500000000,
            "CpuQuota": 50000,
            "CpuPeriod": 100000,
            "Ulimits": [{"Name": "nofile", "Soft": 1024, "Hard": 4096}],
        },
        "NetworkSettings": {
            "Networks": {
                "pager_default": {"Aliases": ["gateway", "pager-gateway-1"], "IPAddress": "10.0.0.5"}
            }
        },
    }
    info.update(overrides)
    return json.dumps([info])


STATS_JSON = json.dumps({"CPUPerc": "1.25%", "MemUsage": "20MiB / 512MiB", "MemPerc": "3.91%"})


def _docker_for_gateway() -> FakeDocker:
    return FakeDocker(
        [
            (("com.docker.compose.service=gateway", "{{.ID}}"), "abc123\n"),
            (("docker inspect", "abc123"), _inspect_json()),
            (("docker stats", "abc123"), STATS_JSON + "\n"),
        ]
    )


def test_container_describe_happy_path() -> None:
    docker = _docker_for_gateway()
    res = _by_name(make_tools(_endpoints(), run=docker))["container_describe"](service="gateway")
    assert res.ok, res.text
    assert "name: pager-gateway-1" in res.text
    assert "image: pager-sut:dev" in res.text
    assert "status=running" in res.text and "restart_count=2" in res.text
    assert "memory_limit: 512 MiB" in res.text
    assert "cpus: 0.5" in res.text and "CpuQuota=50000" in res.text
    assert "nofile=1024/4096" in res.text
    assert "pager_default aliases=gateway,pager-gateway-1" in res.text
    assert "cpu=1.25%" in res.text
    assert "team=edge" in res.text
    assert "com.docker.compose.service" not in res.text


def test_container_describe_filters_env_and_never_shows_secrets() -> None:
    docker = _docker_for_gateway()
    res = _by_name(make_tools(_endpoints(), run=docker))["container_describe"](service="gateway")
    assert res.ok
    for kept in ("SERVICE_VERSION=1.5.0", "ROLE=gateway", "LOG_LEVEL=info", "PAYMENTS_TIMEOUT_MS=800"):
        assert kept in res.text
    assert "GOMEMLIMIT=400MiB" in res.text
    assert "ORDERS_URL=http://orders:8080" in res.text
    for hidden in ("hunter2", "sk_live_abc", "zzz", "UNRELATED_FLAG", "DB_PASSWORD", "PAYMENT_API_KEY"):
        assert hidden not in res.text
    # URL credentials are redacted, never echoed
    assert "topsecretpw" not in res.text
    assert "DATABASE_URL=postgres://app:***@postgres:5432/shop" in res.text


def test_container_describe_falls_back_to_container_name() -> None:
    docker = FakeDocker(
        [
            (("com.docker.compose.service=ledger", "{{.ID}}"), ""),
            (("name=^ledger$",), "f00ba4\n"),
            (("docker inspect", "f00ba4"), _inspect_json(Name="/ledger")),
            (("docker stats", "f00ba4"), RuntimeError("docker stats exited 1: no such container")),
        ]
    )
    res = _by_name(make_tools(_endpoints(), run=docker))["container_describe"](service="ledger")
    assert res.ok, res.text
    assert "container named ledger" in res.text
    assert "name: ledger" in res.text
    assert "stats: unavailable" in res.text


def test_container_describe_rejects_invalid_service() -> None:
    docker = FakeDocker([])
    tool = _by_name(make_tools(_endpoints(), run=docker))["container_describe"]
    for bad in ("gateway; rm -rf /", "Gateway", "a b", "../x", "gateway\n"):
        res = tool(service=bad)
        assert not res.ok
    assert docker.calls == []


def test_list_containers_one_line_each() -> None:
    out = "\n".join(
        [
            json.dumps({"Names": "pager-orders-1", "Image": "pager-sut:dev", "Status": "Up 3 minutes"}),
            json.dumps({"Names": "pager-tempo-1", "Image": "grafana/tempo:2.8.2", "Status": "Exited (137)"}),
            json.dumps({"Names": "apply-agent-s3-1", "Image": "chrislusf/seaweedfs:4.47", "Status": "Up"}),
        ]
    )
    docker = FakeDocker([(("docker ps", "--format json"), out)])
    res = _by_name(make_tools(_endpoints(), run=docker))["list_containers"]()
    assert res.ok
    lines = res.text.splitlines()
    assert lines[0] == "name image status"
    assert len(lines) == 4
    assert lines[1].startswith("apply-agent-s3-1 chrislusf/seaweedfs:4.47 Up")
    assert "pager-tempo-1 grafana/tempo:2.8.2 Exited (137)" in lines


def test_dependency_health_marks_unhealthy_rows() -> None:
    def svc(v: float, s: str) -> dict[str, Any]:
        return _sample(v, service=s)

    series: dict[str, list[dict[str, Any]]] = {
        'up{job="sut"}': [
            svc(1, "gateway"),
            svc(1, "auth"),
            svc(0, "orders"),
            svc(1, "inventory"),
            svc(1, "payments"),
            svc(1, "worker"),
            svc(1, "notifications"),
            svc(1, "provider"),
            svc(1, "provider-b"),
        ],
        "service:http_error_ratio:rate30s": [
            svc(0.01, "gateway"),
            svc(0.2, "auth"),
            svc(0.0, "orders"),
        ],
        "service:http_requests:rate30s": [svc(120.5, "gateway"), svc(40, "auth"), svc(6.6, "payments")],
        P99_QUERY: [
            svc(0.05, "gateway"),
            svc(0.8, "inventory"),
        ],
        'probe_success{job="edge-probe"}': [svc(1, "gateway")],
    }
    docker = FakeDocker(
        [
            (("com.docker.compose.service=redis", "{{.State}}"), "running\n"),
            (("com.docker.compose.service=postgres", "{{.State}}"), "exited\n"),
        ]
    )
    client = httpx.Client(transport=_prom_handler(series))
    res = _by_name(make_tools(_endpoints(), run=docker, http=client))["dependency_health"]()
    assert res.ok, res.text
    flagged = {line.split()[1] for line in res.text.splitlines() if line.startswith("!")}
    assert flagged == {"auth", "orders", "inventory", "postgres"}
    gateway_line = next(line for line in res.text.splitlines() if " gateway " in line)
    assert not gateway_line.startswith("!")
    assert "120.5" in gateway_line and "auth, orders, inventory" in gateway_line
    payments_line = next(line for line in res.text.splitlines() if " payments " in line)
    assert "6.6" in payments_line and " 0.0 " in payments_line
    assert "exited" in next(line for line in res.text.splitlines() if " postgres " in line)


def test_runbook_search_ranks_and_reports_heading(tmp_path: Path) -> None:
    (tmp_path / "ErrorBudgetBurnFast.md").write_text(
        "# Error budget burn\n\nCheck the gateway 5xx ratio first.\nThen gateway logs.\n", encoding="utf-8"
    )
    (tmp_path / "RedisMemory.md").write_text("# Redis memory\n\nEvict keys when full.\n", encoding="utf-8")
    tool = _by_name(make_tools(_endpoints(tmp_path)))["runbook_search"]
    res = tool(query="gateway 5xx")
    assert res.ok
    lines = res.text.splitlines()
    assert lines[0] == "ErrorBudgetBurnFast.md: Error budget burn"
    assert lines[1].strip() == "Check the gateway 5xx ratio first."
    assert "RedisMemory.md" not in res.text
    assert tool(query="nonexistentterm").text.startswith("no runbook matches")


def test_runbook_read_rejects_traversal_and_reads_by_name(tmp_path: Path) -> None:
    (tmp_path / "ErrorBudgetBurnFast.md").write_text("# Error budget burn\n\nSteps.\n", encoding="utf-8")
    tool = _by_name(make_tools(_endpoints(tmp_path)))["runbook_read"]
    for bad in ("../outside", "../outside.md", "sub/ErrorBudgetBurnFast.md", "..", "a\\b", ""):
        res = tool(name=bad)
        assert not res.ok, bad
    assert not tool(name="missing").ok
    res = tool(name="ErrorBudgetBurnFast")
    assert res.ok and res.text.startswith("# Error budget burn")
