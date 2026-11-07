"""The agent's tool registry. Only read-only tools are allowed in (DESIGN I1)."""

from __future__ import annotations

from .tools import observability, ops
from .tools.base import Endpoints, Tool


def build_tools(ep: Endpoints | None = None, *, runbooks: bool = True) -> list[Tool]:
    ep = ep or Endpoints()
    tools = observability.make_tools(ep) + ops.make_tools(ep)
    if not runbooks:  # ablation: tool_agent_no_runbooks
        tools = [t for t in tools if not t.name.startswith("runbook_")]
    bad = [t.name for t in tools if not t.read_only]
    if bad:
        raise RuntimeError(f"write-capable tools in the agent registry: {bad}")
    names = [t.name for t in tools]
    if len(names) != len(set(names)):
        raise RuntimeError(f"duplicate tool names: {names}")
    return tools
