"""Submission rules on the report: bare evidence ids and a one-token remediation target."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from pageragent.schema import IncidentReport, report_tool_schema, validate_report

REPORT: dict[str, Any] = {
    "summary": "s",
    "timeline": [],
    "hypotheses": [
        {
            "service": "inventory",
            "mechanism": "lock_contention",
            "statement": "a job holds row locks",
            "evidence_for": ["E1", "E2"],
            "evidence_against": [],
            "status": "confirmed",
        }
    ],
    "root_cause": {"service": "inventory", "mechanism": "lock_contention", "explanation": "x"},
    "confidence": 0.8,
    "remediation": {
        "action_type": "kill_db_session",
        "target": "ops-reconcile-job",
        "params": {"pid": "192224"},
        "rationale": "r",
        "evidence_refs": ["E2"],
    },
    "unknowns": [],
    "postmortem_md": "pm",
}
KNOWN = {"E1", "E2"}


def with_(path: tuple[str, ...], value: Any) -> dict[str, Any]:
    r = copy.deepcopy(REPORT)
    node = r
    for key in path[:-1]:
        node = node[int(key)] if isinstance(node, list) else node[key]
    node[path[-1]] = value
    return r


def test_valid_report_passes() -> None:
    report, err = validate_report(REPORT, KNOWN)
    assert err is None and report is not None


@pytest.mark.parametrize(
    "path, value",
    [
        (("remediation", "evidence_refs"), ["E2: inventory 0% errors"]),
        (("hypotheses", "0", "evidence_for"), ["Inventory and payments show 0% errors"]),
        (("hypotheses", "0", "evidence_against"), ["e1"]),
        (("hypotheses", "0", "evidence_for"), ["E0"]),
    ],
)
def test_prose_or_malformed_citations_are_rejected(path: tuple[str, ...], value: list[str]) -> None:
    report, err = validate_report(with_(path, value), KNOWN)
    assert report is None and err is not None and "bare evidence ids" in err


@pytest.mark.parametrize(
    "target",
    [
        # incident 029, GLM tool agent: right fix, scored wrong because of the free text
        "postgres pid 192224 (application_name=ops-reconcile-job, idle in transaction 112s)",
        "orders v1.4.0 -> v1.0.0",
        "",
    ],
)
def test_free_text_targets_are_rejected(target: str) -> None:
    report, err = validate_report(with_(("remediation", "target"), target), KNOWN)
    assert report is None and err is not None and "remediation.target" in err


@pytest.mark.parametrize(
    "target",
    [
        "orders",
        "new_pricing=false",
        "orders_user_id_idx",
        "migration:sessions:v2:*",
        "pager-redis-1",
        "mail-relay",
    ],
)
def test_catalogue_style_targets_pass(target: str) -> None:
    report, err = validate_report(with_(("remediation", "target"), target), KNOWN)
    assert err is None and report is not None


def test_tool_schema_carries_the_rules() -> None:
    defs = report_tool_schema()["$defs"]
    assert defs["Remediation"]["properties"]["evidence_refs"]["items"]["pattern"] == "^E[1-9][0-9]*$"
    assert defs["Hypothesis"]["properties"]["evidence_for"]["items"]["pattern"] == "^E[1-9][0-9]*$"
    assert "pattern" in defs["Remediation"]["properties"]["target"]


def test_stored_model_still_reads_reports_written_before_the_rules() -> None:
    # The scorer re-validates archived reports with IncidentReport; they must keep loading.
    old = with_(("remediation", "target"), "postgres pid 192224 (application_name=ops-reconcile-job)")
    old["remediation"]["evidence_refs"] = ["E2: inventory 0% errors"]
    assert IncidentReport.model_validate(old).remediation.target.startswith("postgres")


def fix(action: str, target: str, cause: str = "inventory") -> dict[str, Any]:
    r = with_(("remediation", "action_type"), action)
    r["remediation"]["target"] = target
    r["root_cause"]["service"] = cause
    return r


@pytest.mark.parametrize(
    "action, target, cause",
    [
        ("rollback", "notifications", "provider"),  # E22 provider-slow, no runbooks: a decoy rollback
        ("rollback", "inventory", "redis"),  # E14
        ("restart", "postgres", "inventory"),
        ("restart", "pager-redis-1", "worker"),
        ("scale", "postgres", "orders"),
    ],
)
def test_fix_that_contradicts_the_diagnosis_is_rejected(action: str, target: str, cause: str) -> None:
    report, err = validate_report(fix(action, target, cause), KNOWN)
    assert report is None and err is not None and "remediation:" in err


@pytest.mark.parametrize(
    "action, target, cause",
    [
        ("rollback", "inventory", "inventory"),
        ("restart", "redis", "redis"),
        ("restart", "pager-redis-1", "redis"),
        ("restart", "worker", "inventory"),  # restarting an app service is not covered by this rule
        ("kill_db_session", "ops-reconcile-job", "ops-reconcile-job"),
    ],
)
def test_consistent_fixes_pass(action: str, target: str, cause: str) -> None:
    report, err = validate_report(fix(action, target, cause), KNOWN)
    assert err is None and report is not None
