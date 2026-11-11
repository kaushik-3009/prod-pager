"""Offline campaign analysis keeps overlapping observations and unknowns."""

from __future__ import annotations

import json
import runpy
from pathlib import Path
from typing import Any


def test_campaign_analysis_counts_overlap_and_unrun(tmp_path: Path, monkeypatch: Any) -> None:
    module = runpy.run_path(str(Path(__file__).parents[2] / "scripts" / "analyze_campaign.py"))
    analyze = module["analyze"]
    specs = [{"index": 0, "fault_id": "first"}, {"index": 1, "fault_id": "second"}]
    (tmp_path / "campaign.json").write_text(json.dumps({"conditions": [{"id": "a"}]}))
    (tmp_path / "manifest.json").write_text(json.dumps({"incidents": specs}))
    condition = tmp_path / "conditions" / "a"
    condition.mkdir(parents=True)
    (condition / "manifest.json").write_text("{}")
    incident = condition / "incidents" / "000-first" / "agent"
    incident.mkdir(parents=True)
    events = [
        {"kind": "tool", "name": "promql_instant", "ok": True, "text": "no series"},
        {"kind": "tool", "name": "promql_range", "ok": True, "text": "no series"},
        {"kind": "tool", "name": "logs_search", "ok": False, "text": "error"},
        {"kind": "budget", "reason": "request envelope exceeds limit"},
        {"kind": "report_attempt", "ok": False, "error": "cited evidence ids that do not exist: ['E9']"},
        {"kind": "report_attempt", "ok": False, "error": "cited evidence ids that do not exist: ['E10']"},
        {"kind": "report_attempt", "ok": False, "error": "unknowns: Input should be a valid list"},
        {"kind": "request_failed", "error": "HTTP 429"},
    ]
    (incident / "transcript.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    rows = [
        {
            "incident": "000-first",
            "status": "detected",
            "agent_status": "budget_exhausted",
            "report_present": False,
            "schema_valid": False,
            "citations_valid": None,
            "field_service_primary": None,
            "field_mechanism": None,
        },
        {
            "incident": "001-second",
            "status": "unrun",
            "agent_status": None,
            "report_present": False,
            "schema_valid": False,
            "citations_valid": None,
            "field_service_primary": None,
            "field_mechanism": None,
        },
    ]
    monkeypatch.setitem(analyze.__globals__, "score_runs", lambda _: {"incidents": rows})
    result = analyze(tmp_path)
    summary = result["conditions"]["a"]
    assert result["physical_statuses"] == {"unrun_or_missing": 2}
    assert summary["planned"] == 2 and summary["citations_unknown"] == 2
    assert summary["physical_statuses"] == {"detected": 1, "unrun": 1}
    assert summary["observations"]["tool_error"] == 1
    assert summary["observations"]["repeated_empty_promql"] == 1
    assert summary["observations"]["request_envelope_limit"] == 1
    assert summary["observations"]["rejected_submission_invalid_citations"] == 1
    assert summary["observations"]["rejected_submission_invalid_schema"] == 1
    assert summary["observations"]["provider_429"] == 1
    assert summary["observations"]["transcript_missing_without_observed_invocation"] == 1
    assert summary["observation_denominator"] == 2
