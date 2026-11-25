"""The investigator's tool registry (DESIGN I1).

Only tools on READ_ONLY_TOOLS may be offered to the model. Each name on the list
was reviewed to only read: HTTP GETs (including code-host APIs), SELECTs as pager_ro, docker ps/inspect/stats,
Redis XINFO/XPENDING/XRANGE as pager_ro, and files under the runbook directory.
Adding a tool means reviewing it and adding its name here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .tools import code, kube, observability, ops, queue
from .tools.base import Endpoints, Tool

if TYPE_CHECKING:
    from .config import Config

LAB_TOOLS = frozenset(
    {
        "promql_instant",
        "promql_range",
        "metrics_list",
        "alerts_active",
        "logs_search",
        "traces_search",
        "trace_get",
        "recent_changes",
        "feature_flags",
        "db_activity",
        "container_describe",
        "list_containers",
        "dependency_health",
        "runbook_search",
        "runbook_read",
        "queue_inspect",
    }
)
# Reviewed read-only tools for systems other than the lab: kubectl get/logs/auth can-i only.
KUBERNETES_TOOLS = frozenset(
    {"k8s_pods", "k8s_events", "k8s_rollouts", "k8s_describe", "k8s_logs", "argocd_apps"}
)
# Commits and releases from a code host: HTTP GETs with an optional read-only token.
CODE_TOOLS = frozenset({"code_changes"})
READ_ONLY_TOOLS = LAB_TOOLS | KUBERNETES_TOOLS | CODE_TOOLS


def build_tools(ep: Endpoints | None = None, *, runbooks: bool = True) -> list[Tool]:
    ep = ep or Endpoints()
    tools = observability.make_tools(ep) + ops.make_tools(ep) + queue.make_tools()
    names = [t.name for t in tools]
    if unreviewed := set(names) - READ_ONLY_TOOLS:
        raise RuntimeError(f"tools not on the read-only allowlist: {sorted(unreviewed)}")
    if len(names) != len(set(names)):
        raise RuntimeError(f"duplicate tool names: {names}")
    if not runbooks:  # ablation: tool_agent_no_runbooks
        tools = [t for t in tools if not t.name.startswith("runbook_")]
    return tools


# Tools offered only when the source they read is configured.
NEEDS: dict[str, str] = {
    "promql_instant": "prometheus",
    "promql_range": "prometheus",
    "alerts_active": "prometheus",
    "metrics_list": "prometheus",
    "logs_search": "logs",
    "traces_search": "traces",
    "trace_get": "traces",
    "db_activity": "postgres",
    "recent_changes": "change_ledger",
    "feature_flags": "change_ledger",
    "container_describe": "docker",
    "list_containers": "docker",
    "dependency_health": "lab",  # reads the lab's own recording rules and service graph
    "runbook_search": "runbooks",
    "runbook_read": "runbooks",
    "queue_inspect": "redis",
    "k8s_pods": "kubernetes",
    "k8s_events": "kubernetes",
    "k8s_rollouts": "kubernetes",
    "k8s_describe": "kubernetes",
    "k8s_logs": "kubernetes",
    "argocd_apps": "argocd",
    "code_changes": "code",
}


def available(cfg: Config) -> set[str]:
    s = cfg.sources
    have = {
        "prometheus": s.prometheus is not None,
        "logs": s.loki is not None or s.elasticsearch is not None or s.victorialogs is not None,
        "traces": any(x is not None for x in (s.tempo, s.jaeger_url, s.zipkin_url)),
        "postgres": s.postgres_dsn is not None,
        "change_ledger": s.postgres_dsn is not None and s.change_ledger,
        "docker": s.compose_project is not None,
        "runbooks": s.runbooks_dir is not None,
        "redis": s.redis_url is not None,
        "lab": cfg.lab,
        "kubernetes": s.kubernetes is not None,
        "argocd": s.kubernetes is not None and s.kubernetes.argocd_namespace is not None,
        "code": s.code is not None,
    }
    return {name for name, need in NEEDS.items() if have[need]}


def build_tools_for(cfg: Config, *, runbooks: bool = True) -> list[Tool]:
    """The read-only tools for a configured system: only those whose source is set.

    The lab config returns exactly build_tools(), so benchmark runs are unchanged.
    """
    if cfg.lab:
        return build_tools(runbooks=runbooks)
    import httpx
    import psycopg

    from .tools.base import HTTP_TIMEOUT_S

    s = cfg.sources
    ep = Endpoints(
        prometheus=s.prometheus.url if s.prometheus else "http://unset",
        loki=s.loki.url if s.loki else "http://unset",
        tempo=s.tempo.url if s.tempo else "http://unset",
        runbooks_dir=s.runbooks_dir or "runbooks",
        compose_project=s.compose_project or "",
    )
    http = httpx.Client(timeout=HTTP_TIMEOUT_S, auth=s.auth())  # Grafana token: its proxy path only
    dsn = s.postgres_dsn

    def pg_connect() -> object:
        return psycopg.connect(dsn or "", connect_timeout=3)

    from functools import partial

    from .tools import backends

    label = s.loki.service_label if s.loki else "service_name"
    logs = None
    if s.elasticsearch:
        es = s.elasticsearch
        fields = backends.ElasticFields(
            es.index, es.time_field, es.message_field, es.service_field, es.level_field
        )
        logs = (
            "Elasticsearch/OpenSearch",
            partial(backends.es_logs_search, http, es.url, fields, es.headers()),
        )
    elif s.victorialogs:
        vl = s.victorialogs
        logs = (
            "VictoriaLogs",
            partial(
                backends.vl_logs_search,
                http,
                vl.url,
                backends.VictoriaFields(vl.service_field, vl.level_field),
                vl.headers(),
            ),
        )
    traces = None
    if s.jaeger_url:
        traces = (
            "Jaeger",
            partial(backends.jaeger_traces_search, http, s.jaeger_url),
            partial(backends.jaeger_trace_get, http, s.jaeger_url),
        )
    elif s.zipkin_url:
        traces = (
            "Zipkin",
            partial(backends.zipkin_traces_search, http, s.zipkin_url),
            partial(backends.zipkin_trace_get, http, s.zipkin_url),
        )
    tools = (
        observability.make_tools(ep, http, loki_service_label=label, logs=logs, traces=traces)
        + ops.make_tools(ep, pg_connect=pg_connect, http=http)
        + queue.make_tools(queue.connector(s.redis_url or ""))
    )
    if s.kubernetes:
        kubectl = kube.guarded(s.kubernetes.base())
        tools += kube.make_tools(kubectl, argocd_namespace=s.kubernetes.argocd_namespace)
    if s.code:
        tools += code.make_tools(http, s.code)
    names = [t.name for t in tools]
    if unreviewed := set(names) - READ_ONLY_TOOLS:
        raise RuntimeError(f"tools not on the read-only allowlist: {sorted(unreviewed)}")
    keep = available(cfg)
    if not runbooks:
        keep = {n for n in keep if not n.startswith("runbook_")}
    return [t for t in tools if t.name in keep]
