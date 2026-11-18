"""The investigator's tool registry (DESIGN I1).

Only tools on READ_ONLY_TOOLS may be offered to the model. Each name on the list
was reviewed to only read: HTTP GETs, SELECTs as pager_ro, docker ps/inspect/stats,
Redis XINFO/XPENDING/XRANGE as pager_ro, and files under the runbook directory.
Adding a tool means reviewing it and adding its name here.
"""

from __future__ import annotations

from .tools import observability, ops, queue
from .tools.base import Endpoints, Tool

READ_ONLY_TOOLS = frozenset(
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
