"""Offline single-prompt baseline behavior."""

import json
from pathlib import Path
from typing import Any

import pytest

from pageragent import ScriptedModel, investigate, investigation
from pageragent.tools.base import Tool, ToolResult


@pytest.mark.parametrize("citation,expected", [("E1", "complete"), ("E999", "failed")])
def test_one_call_and_citation_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, citation: str, expected: str
) -> None:
    names = [
        "alerts_active",
        "dependency_health",
        "recent_changes",
        "feature_flags",
        "promql_instant",
        "logs_search",
        "traces_search",
        "runbook_search",
    ]
    calls: list[str] = []

    def make_tool(name: str) -> Tool:
        def read(**kwargs: Any) -> ToolResult:
            calls.append(name)
            return ToolResult(text="observed evidence")

        return Tool(name, "read-only", {"type": "object"}, read)

    monkeypatch.setattr(investigation, "build_tools", lambda **_: [make_tool(n) for n in names])
    report = {
        "summary": "incident",
        "timeline": [],
        "hypotheses": [
            {
                "service": "orders",
                "mechanism": "feature_flag",
                "statement": "flag",
                "evidence_for": [citation],
                "status": "likely",
            }
        ],
        "root_cause": {"service": "orders", "mechanism": "feature_flag", "explanation": "flag"},
        "confidence": 0.5,
        "remediation": {
            "action_type": "set_flag",
            "target": "new_pricing=false",
            "rationale": "disable",
            "evidence_refs": [citation],
        },
        "postmortem_md": "incident",
    }
    model = ScriptedModel(
        [
            {
                "content": [{"type": "tool_use", "name": "submit_report", "id": "1", "input": report}],
                "usage": {},
                "model": "scripted",
            }
        ]
    )
    state = investigate(
        [{"labels": {"service": "orders", "alertname": "ErrorBudgetBurnSlow"}}],
        tmp_path,
        "incident",
        model,
        strategy="single_prompt",
    )
    assert model.calls == 1
    assert state["status"] == expected
    assert (tmp_path / "report.json").exists() == (expected == "complete")
    assert {"logs_search", "traces_search", "runbook_search"} <= set(calls)
    events = [json.loads(line) for line in (tmp_path / "transcript.jsonl").read_text().splitlines()]
    assert sum(e["kind"] == "llm" for e in events) == 1
    assert any(e["kind"] == "report_attempt" and e["ok"] == (expected == "complete") for e in events)
    assert events[-1]["kind"] == "finish"
    assert json.loads((tmp_path / "run.json").read_text())["strategy"] == "single_prompt"


def test_checkpoint_reuses_bundle_and_cached_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []

    def read(**kwargs: Any) -> ToolResult:
        calls.append(1)
        return ToolResult(text="fixed evidence")

    monkeypatch.setattr(
        investigation,
        "build_tools",
        lambda **_: [Tool("alerts_active", "read-only", {"type": "object"}, read)],
    )
    response = {"content": [], "usage": {"input_tokens": 2, "output_tokens": 1}, "model": "scripted"}
    first = ScriptedModel([response])
    checkpoint = tmp_path / "checkpoint"
    investigate([], tmp_path / "agent", "incident", first, strategy="single_prompt", checkpoint=checkpoint)
    assert first.calls == 1
    assert len(calls) == 1
    second = ScriptedModel([])
    state = investigate(
        [], tmp_path / "agent", "incident", second, strategy="single_prompt", checkpoint=checkpoint
    )
    assert second.calls == 0
    assert len(calls) == 1
    assert state["usage"]["llm_calls"] == 1
    with pytest.raises(ValueError, match="identity"):
        investigate(
            [{}], tmp_path / "agent", "incident", second, strategy="single_prompt", checkpoint=checkpoint
        )
    with pytest.raises(ValueError, match="output of another run"):
        investigate([], tmp_path / "agent", "other", second, strategy="single_prompt", checkpoint=checkpoint)


def test_deadline_interrupts_evidence_collection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    def slow(**kwargs: Any) -> ToolResult:
        time.sleep(1)
        return ToolResult(text="late")

    monkeypatch.setattr(
        investigation,
        "build_tools",
        lambda **_: [Tool("alerts_active", "read-only", {"type": "object"}, slow)],
    )
    model = ScriptedModel([])
    state = investigate([], tmp_path, "incident", model, strategy="single_prompt", deadline_s=0.05)
    assert state["status"] == "deadline_exceeded"
    assert model.calls == 0
