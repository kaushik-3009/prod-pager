"""Golden checks against the committed E11 recordings, without model calls."""

import json
import tarfile
from pathlib import Path

import pytest

from pagerbench.scoring import score_runs

ARCHIVE = Path(__file__).resolve().parents[2] / "evidence/m3-cloud-20261110.tar.gz"


@pytest.fixture
def recorded(tmp_path: Path) -> Path:
    with tarfile.open(ARCHIVE) as archive:
        archive.extractall(tmp_path, filter="data")
    return tmp_path / "runs/cloud-m3-morph"


def test_recorded_budget_and_detection(recorded: Path) -> None:
    scored = score_runs([recorded])
    flag = scored["incidents"][0]
    assert flag["status"] == "detected"
    assert flag["agent_status"] == "budget_exhausted"
    assert flag["schema_and_citations_valid"]
    assert flag["field_service_primary"] and flag["field_mechanism"]
    assert flag["field_remediation"]
    assert not flag["rca_strict"] and not flag["remediation_correct"]
    metrics = scored["groups"][0]["metrics"]
    assert metrics["detection_rate"]["numerator"] == 2
    assert metrics["detection_rate"]["denominator"] == 3
    assert metrics["rca_strict"]["denominator"] == 2
    assert metrics["cost"]["complete"] == 2


def test_crash_citations_and_unrun(recorded: Path) -> None:
    incident = recorded / "incidents/000-flag-new-pricing"
    result_path = incident / "result.json"
    result = json.loads(result_path.read_text())
    result["agent"] = None
    result_path.write_text(json.dumps(result))
    (incident / "agent/report.json").unlink()
    manifest_path = recorded / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["incidents"].append({"index": 99, "fault_id": "flag-new-pricing", "seed": 1})
    manifest_path.write_text(json.dumps(manifest))
    scored = score_runs([recorded])
    assert scored["incidents"][0]["rca_strict"] is False
    assert scored["incidents"][0]["attempted"]
    assert not scored["incidents"][0]["invocation_observed"]
    assert scored["incidents"][0]["billing_uncertain"]
    assert scored["incidents"][-1]["status"] == "unrun"
    assert scored["groups"][0]["metrics"]["rca_strict"]["denominator"] == 2


def test_missing_citation_and_repeat_protection(recorded: Path) -> None:
    report_path = recorded / "incidents/000-flag-new-pricing/agent/report.json"
    report = json.loads(report_path.read_text())
    report["remediation"]["evidence_refs"] = ["E999999"]
    report_path.write_text(json.dumps(report))
    row = score_runs([recorded])["incidents"][0]
    assert not row["schema_and_citations_valid"]
    assert row["missing_citations"] == ["E999999"]
    with pytest.raises(ValueError, match="duplicate"):
        score_runs([recorded, recorded])
