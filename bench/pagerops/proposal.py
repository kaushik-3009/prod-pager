"""Validate report provenance and build an operator-reviewable rollback proposal."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import psycopg

from pageragent import IncidentReport, validate_report
from pagerbench import deploys

from .actions import SERVICES, Actions
from .calibration import track_record

SECRET_KEY = re.compile(
    r"password|passwd|secret|token|api[_-]?key|credential|private[_-]?key|authorization", re.I
)
SECRET_TEXT = re.compile(
    r"(?i)(password|passwd|secret|token|api[_-]?key|credential)([\"']?\s*[=:]\s*[\"']?)([^\s,;\"']+)"
)


def excerpt(value: Any, limit: int = 1000) -> str:
    text = re.sub(
        r"(?i)(authorization[\"']?\s*[:=]\s*[\"']?)(?:bearer\s+)?[^\s,;\"']+", r"\1[REDACTED]", str(value)
    )
    text = re.sub(r"(?i)(\bbearer\s+)[^\s,;\"']+", r"\1[REDACTED]", text)
    text = SECRET_TEXT.sub(r"\1\2[REDACTED]", text)
    text = re.sub(r"([A-Za-z][A-Za-z0-9+.-]*://)[^/\s?#]*@", r"\1[REDACTED]@", text)
    return text if len(text) <= limit else text[:limit] + "… [excerpt truncated]"


def redact_config(value: Any, depth: int = 0) -> Any:
    if depth >= 4:
        return "[nested content omitted]"
    if isinstance(value, dict):
        result = {}
        for key, item in list(value.items())[:40]:
            label = str(key)[:120]
            result[label] = "[REDACTED]" if SECRET_KEY.search(label) else redact_config(item, depth + 1)
        if len(value) > 40:
            result["[additional keys omitted]"] = len(value) - 40
        return result
    if isinstance(value, list):
        return [redact_config(item, depth + 1) for item in value[:20]]
    if isinstance(value, str):
        return excerpt(value, 300)
    return value


def bounded_config(value: Any) -> Any:
    redacted = redact_config(value)
    if len(json.dumps(redacted, ensure_ascii=False)) > 5000:
        return {"[configuration omitted]": "Redacted configuration exceeds the review size limit."}
    return redacted


def review_bundle(
    report: dict[str, Any],
    evidence: dict[str, dict[str, Any]],
    current: str,
    current_config: Any,
    previous_config: Any,
) -> dict[str, Any]:
    refs = list(dict.fromkeys(report["remediation"]["evidence_refs"]))
    root = report["root_cause"]
    return {
        "summary": excerpt(report["summary"], 1500),
        "root_cause": {
            "service": excerpt(root["service"], 120),
            "mechanism": root["mechanism"],
            "explanation": excerpt(root["explanation"], 1500),
        },
        "confidence": report.get("confidence"),
        "track_record": track_record(report.get("confidence")),
        "remediation_rationale": excerpt(report["remediation"]["rationale"], 1500),
        "unknowns": [excerpt(item, 500) for item in report["unknowns"][:8]],
        "current_version": excerpt(current, 120),
        "current_config": bounded_config(current_config),
        "previous_config": bounded_config(previous_config),
        "evidence": [
            {
                "id": ref,
                "tool": excerpt(evidence[ref].get("name", "unknown"), 120),
                "ok": evidence[ref].get("ok"),
                "text": excerpt(evidence[ref].get("text", "")),
            }
            for ref in refs[:6]
        ],
        "evidence_excerpts": True,
        "evidence_omitted": max(0, len(refs) - 6),
        "unknowns_omitted": max(0, len(report["unknowns"]) - 8),
    }


def read_report(
    report_path: Path, transcript_path: Path, run_path: Path, allow_budget: bool
) -> tuple[dict[str, Any], dict[str, Any], dict[str, dict[str, Any]], dict[str, str]]:
    report_bytes = report_path.read_bytes()
    transcript_bytes = transcript_path.read_bytes()
    run_bytes = run_path.read_bytes()
    report = json.loads(report_bytes)
    run = json.loads(run_bytes)
    if not isinstance(report, dict) or not isinstance(run, dict):
        raise ValueError("report and run metadata must be JSON objects")
    status = run.get("status")
    if status != "complete" and not (allow_budget and status == "budget_exhausted"):
        raise ValueError("run must be complete; budget exhaustion requires --allow-budget-exhausted")
    if not isinstance(run.get("incident_id"), str) or not run["incident_id"].strip():
        raise ValueError("run metadata must contain an incident ID")
    evidence: dict[str, dict[str, Any]] = {}
    pending_reports: list[Any] = []
    accepted_reports: list[Any] = []
    finish: dict[str, Any] | None = None
    for line in transcript_bytes.splitlines():
        item = json.loads(line)
        if not isinstance(item, dict):
            raise ValueError("transcript entries must be objects")
        if item.get("kind") == "llm":
            response = item.get("response", {})
            if isinstance(response, dict):
                for block in response.get("content", []):
                    if (
                        isinstance(block, dict)
                        and block.get("type") == "tool_use"
                        and block.get("name") == "submit_report"
                    ):
                        pending_reports.append(block.get("input"))
        elif item.get("kind") == "report_attempt":
            if not pending_reports:
                raise ValueError("report attempt has no corresponding transcript submission")
            submission = pending_reports.pop(0)
            if item.get("ok") is True:
                accepted_reports.append(submission)
        elif item.get("kind") == "finish":
            finish = item
        eid = item.get("evidence_id")
        if item.get("kind") == "tool" and isinstance(eid, str) and eid:
            if eid in evidence:
                raise ValueError("duplicate transcript evidence ID")
            evidence[eid] = item
    validated, error = validate_report(report, set(evidence))
    if validated is None:
        raise ValueError(f"invalid report: {error}")
    if not accepted_reports:
        raise ValueError("transcript has no accepted report submission")
    try:
        accepted = IncidentReport.model_validate(accepted_reports[-1]).model_dump(mode="json")
    except ValueError as exc:
        raise ValueError("accepted transcript submission is invalid") from exc
    if accepted != validated:
        raise ValueError("report does not match accepted transcript submission")
    if finish is None or finish.get("status") != status:
        raise ValueError("transcript finish status does not match run metadata")
    if "usage" in run and finish.get("usage") != run["usage"]:
        raise ValueError("transcript usage does not match run metadata")
    remediation = validated["remediation"]
    if remediation["action_type"] != "rollback" or remediation["target"] not in SERVICES:
        raise ValueError("only rollback of a lab app service is supported")
    params = remediation["params"]
    if set(params) - {"from", "from_version", "to", "to_version"}:
        raise ValueError("unsupported rollback parameter")
    if {"from", "from_version"} <= set(params) or {"to", "to_version"} <= set(params):
        raise ValueError("duplicate rollback version constraint")
    provenance = {
        "report_sha256": hashlib.sha256(report_bytes).hexdigest(),
        "transcript_sha256": hashlib.sha256(transcript_bytes).hexdigest(),
        "run_sha256": hashlib.sha256(run_bytes).hexdigest(),
        "run_status": str(status),
        "report_version_constraints": json.dumps(params, sort_keys=True, separators=(",", ":")),
        "budget_exhaustion_acknowledged": str(status == "budget_exhausted").lower(),
    }
    return validated, run, evidence, provenance


def validate_versions(params: dict[str, str], current: str, previous: str) -> None:
    for key, expected in (
        ("from", current),
        ("from_version", current),
        ("to", previous),
        ("to_version", previous),
    ):
        if key in params and params[key] != expected:
            raise ValueError(f"rollback {key} does not match the deployment ledger")


def propose_from_report(
    store: Actions,
    adapter: Any,
    report_path: Path,
    transcript_path: Path,
    run_path: Path,
    allow_budget: bool = False,
) -> str:
    report, run, evidence, provenance = read_report(report_path, transcript_path, run_path, allow_budget)
    remediation = report["remediation"]
    target = remediation["target"]
    with deploys.control_lock():
        with psycopg.connect(deploys.PG_DSN, connect_timeout=5) as conn:
            rows = conn.execute(
                "SELECT id,version,config FROM ops.deploys WHERE service=%s ORDER BY ts DESC,id DESC LIMIT 2",
                (target,),
            ).fetchall()
        if len(rows) != 2:
            raise ValueError("rollback requires two deployment records")
        validate_versions(remediation["params"], rows[0][1], rows[1][1])
        snapshot = {
            "target": target,
            "deploy_id": rows[0][0],
            "previous_id": rows[1][0],
            "previous_version": rows[1][1],
            "previous_config": dict(rows[1][2] or {}),
        }
        adapter.check(snapshot)
        review = review_bundle(report, evidence, rows[0][1], rows[0][2] or {}, rows[1][2] or {})
        provenance["review_json"] = json.dumps(review, sort_keys=True, separators=(",", ":"))
        return store.propose(
            run["incident_id"],
            target,
            remediation["evidence_refs"],
            set(evidence),
            rows[0][0],
            rows[1][0],
            rows[1][1],
            dict(rows[1][2] or {}),
            provenance,
        )
