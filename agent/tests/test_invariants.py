"""Design invariants that are cheap to check statically (DESIGN §6)."""

import ast
from pathlib import Path

from pageragent import registry, taxonomy
from pageragent.tools.base import Endpoints
from pagerbench.faults import base as bench_base

AGENT_SRC = Path(taxonomy.__file__).parent


def test_taxonomy_matches_bench() -> None:
    assert [(m.name, m.value) for m in taxonomy.Mechanism] == [
        (m.name, m.value) for m in bench_base.Mechanism
    ]
    assert [(m.name, m.value) for m in taxonomy.ActionType] == [
        (m.name, m.value) for m in bench_base.ActionType
    ]


def test_agent_never_imports_bench() -> None:
    """I3: the agent package cannot reach the fault catalogue / ground truth."""
    offenders = []
    for py in AGENT_SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(py.read_text())):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module]
            offenders += [f"{py.name}:{m}" for m in mods if m.split(".")[0] == "pagerbench"]
    assert offenders == []


def test_registry_is_read_only_and_complete() -> None:
    """I1: every registered tool is read-only; the M3 tool list is present."""
    tools = registry.build_tools(Endpoints())
    assert all(t.read_only for t in tools)
    names = {t.name for t in tools}
    for required in (
        "promql_instant", "promql_range", "alerts_active", "logs_search", "traces_search", "trace_get",
        "recent_changes", "feature_flags", "db_activity", "container_describe", "list_containers",
        "dependency_health", "runbook_search", "runbook_read",
    ):  # fmt: skip
        assert required in names
    assert not {n for n in names if n.startswith("runbook_")} & {
        t.name for t in registry.build_tools(Endpoints(), runbooks=False)
    }


def test_agent_db_role_is_read_only() -> None:
    from pageragent.tools import ops

    assert ops.AGENT_DSN.startswith("postgresql://pager_ro:")
