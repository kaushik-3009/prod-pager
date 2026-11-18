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
    with pytest.raises(ValueError, match="distinct"):
        score_runs([recorded, recorded])


def test_recorded_usage_distributions_and_missing_values(recorded: Path) -> None:
    metrics = score_runs([recorded])["groups"][0]["metrics"]
    dist = metrics["distributions"]
    assert dist["ttd_s"] == {
        "n": 2,
        "mean": pytest.approx(82.7),
        "p50": 43.3,
        "p90": 122.1,
    }
    assert dist["detection_latency_s"]["p90"] == 63.1
    assert dist["tool_calls"]["mean"] == 48
    assert dist["model_call_count"]["mean"] == 31
    assert dist["peak_input_tokens"]["p90"] == 16821
    assert dist["cost_usd"]["n"] == 2
    assert metrics["agent_status_counts"] == {"budget_exhausted": 2}
    assert metrics["report_counts"]["schema_and_citations_valid"] == 2
    assert metrics["cost"]["billing_uncertain_attempts"] == 2
    # The undetected incident has no agent usage and must not add a zero sample.
    assert dist["input_tokens"]["n"] == 2


def test_acceptable_rollback_of_a_config_fault_is_not_harmful() -> None:
    from types import SimpleNamespace
    from typing import Any, cast

    from pagerbench.faults.catalog import BY_ID
    from pagerbench.scoring import _fields

    def report(target: str) -> Any:
        enum = SimpleNamespace
        return cast(
            Any,
            SimpleNamespace(
                root_cause=SimpleNamespace(
                    service="notifications", mechanism=enum(value="config_regression")
                ),
                remediation=SimpleNamespace(action_type=enum(value="rollback"), target=target),
            ),
        )

    truth = BY_ID["notifications-timeout-config"].truth.to_json()
    right = _fields(report("notifications"), truth, "notifications-timeout-config")
    assert right["field_remediation"] and not right["harmful_action"]
    decoy = _fields(report("orders"), truth, "notifications-timeout-config")
    assert decoy["harmful_action"] and not decoy["field_remediation"]
    versioned = _fields(report("notifications v1.1.0 -> v1.0.0"), truth, "notifications-timeout-config")
    assert versioned["field_remediation"] and not versioned["harmful_action"]
    container = _fields(report("pager-notifications-1"), truth, "notifications-timeout-config")
    assert container["field_remediation"] and not container["harmful_action"]


def test_truth_source_recorded_or_catalog(tmp_path: Path) -> None:
    from pagerbench.scoring import _truth

    old = {"service": "inventory", "mechanism": "lock_contention"}
    (tmp_path / "ground_truth.json").write_text(json.dumps(old))
    assert _truth(tmp_path, "db-lock-contention", "recorded") == old
    assert _truth(tmp_path, "db-lock-contention", "catalog")["service"] == "ops-reconcile-job"
    # An incident with no recorded truth stays unscored under either source.
    empty = tmp_path / "none"
    empty.mkdir()
    assert _truth(empty, "db-lock-contention", "catalog") is None
    with pytest.raises(ValueError):
        _truth(tmp_path, "db-lock-contention", "latest")
