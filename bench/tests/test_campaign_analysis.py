"""Offline campaign analysis keeps overlapping observations and unknowns."""

from __future__ import annotations

import json
import runpy
from pathlib import Path
from typing import Any


def test_campaign_analysis_counts_overlap_and_unrun(tmp_path: Path, monkeypatch: Any) -> None:
    module = runpy.run_path(str(Path(__file__).parents[2] / "scripts" / "analyze_campaign.py"))
    analyze = module["analyze"]
    specs = [
        {"index": 0, "fault_id": "first"},
        {"index": 1, "fault_id": "second"},
        {"index": 2, "fault_id": "third"},
    ]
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
        {"kind": "request_attempt"},
        {"kind": "llm"},
        {"kind": "llm", "replayed": True},
    ]
    (incident / "transcript.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    rows = [
        {
            "incident": "000-first",
            "status": "detected",
            "agent_status": "budget_exhausted",
            "invocation_observed": True,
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
        {
            "incident": "002-third",
            "status": "detected",
            "agent_status": "failed",
            "invocation_observed": True,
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
    assert result["physical_statuses"] == {"unrun_or_missing": 3}
    assert summary["planned"] == 3 and summary["citations_unknown"] == 3
    assert summary["physical_statuses"] == {"detected": 2, "unrun": 1}
    assert summary["observations"]["tool_error"] == 1
    assert summary["observations"]["repeated_empty_promql"] == 1
    assert summary["observations"]["request_envelope_limit"] == 1
    assert summary["observations"]["rejected_submission_invalid_citations"] == 1
    assert summary["observations"]["rejected_submission_invalid_schema"] == 1
    assert summary["observations"]["provider_429"] == 1
    assert summary["observations"]["transcript_missing_without_observed_invocation"] == 1
    assert summary["observation_denominator"] == 3
    activity = summary["activity"]
    assert activity["unknown_transcripts"] == 1
    distributions = activity["distributions"]
    assert distributions["recorded_read_tool_results"]["mean"] == 3
    assert distributions["recorded_report_submissions"]["mean"] == 3
    assert distributions["nonreplayed_parsed_llm_responses"]["mean"] == 1
    assert distributions["recorded_request_attempt_intents"]["mean"] == 1
    assert all(item["n"] == 1 for item in distributions.values())


def test_campaign_archive_redacts_and_excludes_checkpoints(tmp_path: Path) -> None:
    import hashlib
    import subprocess
    import sys
    import tarfile

    root = tmp_path / "campaign"
    root.mkdir()
    for name in ("campaign.json", "manifest.json", "scorecard.json"):
        (root / name).write_text("{}")
    (root / "budget.sqlite").write_bytes(b"budget database")
    (root / "checkpoint.sqlite").write_bytes(b"checkpoint database")
    (root / "checkpoint.sqlite-wal").write_bytes(b"checkpoint sidecar")
    (root / "checkpoint.sqlite.baseline.json").write_text('{"baseline": true}')
    source = b"https://openrouter.ai/workspaces/abc/keys/abcdefghijklmnop12345678"
    (root / "failure.log").write_bytes(source)
    script = Path(__file__).parents[2] / "scripts" / "archive_campaign.py"
    output = tmp_path / "campaign.tar.gz"
    subprocess.run([sys.executable, str(script), str(root), "--out", str(output)], check=True)
    assert output.stat().st_mode & 0o777 == 0o644
    with tarfile.open(output, "r:gz") as tar:
        assert all(member.mode == 0o644 for member in tar.getmembers())
        names = tar.getnames()
        assert "campaign/checkpoint.sqlite.baseline.json" in names
        assert "campaign/checkpoint.sqlite" not in names and "campaign/checkpoint.sqlite-wal" not in names
        assert tar.extractfile("campaign/budget.sqlite").read() == b"budget database"
        clean = tar.extractfile("campaign/failure.log").read()
        assert clean.endswith(b"[REDACTED]") and b"abcdefghijklmnop12345678" not in clean
        manifest = json.load(tar.extractfile("archive-manifest.json"))
        log = next(item for item in manifest["members"] if item["path"] == "campaign/failure.log")
        assert log["redactions"] == 1 and log["original_sha256"] == hashlib.sha256(source).hexdigest()
        assert log["archived_sha256"] == hashlib.sha256(clean).hexdigest()
    assert (root / "failure.log").read_bytes() == source
    (root / "secret.json").write_text('"' + "sk-or-v1-" + "a" * 64 + '"')
    failed = tmp_path / "failed.tar.gz"
    result = subprocess.run(
        [sys.executable, str(script), str(root), "--out", str(failed)], capture_output=True
    )
    assert result.returncode != 0 and not failed.exists()
