"""Design invariants that are cheap to check statically (DESIGN §6)."""

import ast
from pathlib import Path

import pytest

from pageragent import registry, schema
from pageragent.tools import ops
from pageragent.tools.base import Endpoints, Tool, ToolResult
from pagerbench.faults import base as bench_base

AGENT_SRC = Path(schema.__file__).parent


def test_taxonomy_matches_bench() -> None:
    assert [(m.name, m.value) for m in schema.Mechanism] == [(m.name, m.value) for m in bench_base.Mechanism]
    assert [(m.name, m.value) for m in schema.ActionType] == [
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


def test_registry_offers_exactly_the_read_only_allowlist() -> None:
    """I1: the registry offers only reviewed read-only tools, and refuses anything else."""
    assert {t.name for t in registry.build_tools(Endpoints())} == registry.LAB_TOOLS
    without = {t.name for t in registry.build_tools(Endpoints(), runbooks=False)}
    assert without == {n for n in registry.LAB_TOOLS if not n.startswith("runbook_")}


def test_registry_rejects_a_tool_not_on_the_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    extra = Tool("restart_service", "writes", {"type": "object"}, lambda: ToolResult(text=""))
    real = ops.make_tools
    monkeypatch.setattr(ops, "make_tools", lambda ep: [*real(ep), extra])
    with pytest.raises(RuntimeError, match="restart_service"):
        registry.build_tools(Endpoints())


def test_agent_db_role_is_read_only() -> None:
    assert ops.AGENT_DSN.startswith("postgresql://pager_ro:")


def test_lab_tool_definitions_are_frozen() -> None:
    """Benchmark runs fingerprint the tools the model sees; integration work must not change them.

    If a lab tool is changed on purpose, regenerate fixtures/lab-tool-defs.json and say so in
    EVIDENCE.md, because results before and after are no longer comparable.
    """
    import json
    from pathlib import Path

    snapshot = Path(__file__).parent / "fixtures" / "lab-tool-defs.json"
    current = [[t.name, t.description, t.input_schema] for t in registry.build_tools(Endpoints())]
    assert current == json.loads(snapshot.read_text())
