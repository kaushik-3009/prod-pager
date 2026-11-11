"""Validate report provenance and build an operator-reviewable rollback proposal."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import psycopg

from pageragent.graph import Investigator
from pagerbench import deploys

from .actions import SERVICES, Actions


def read_report(
    report_path: Path, transcript_path: Path, run_path: Path, allow_budget: bool
) -> tuple[dict[str, Any], dict[str, Any], set[str], dict[str, str]]:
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
    for line in transcript_bytes.splitlines():
        item = json.loads(line)
        if not isinstance(item, dict):
            raise ValueError("transcript entries must be objects")
        eid = item.get("evidence_id")
        if item.get("kind") == "tool" and isinstance(eid, str) and eid:
            if eid in evidence:
                raise ValueError("duplicate transcript evidence ID")
            evidence[eid] = item
    validated, error = Investigator._validate_report(report, evidence)
    if validated is None:
        raise ValueError(f"invalid report: {error}")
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
    return validated, run, set(evidence), provenance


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
        return store.propose(
            run["incident_id"],
            target,
            remediation["evidence_refs"],
            evidence,
            rows[0][0],
            rows[1][0],
            rows[1][1],
            dict(rows[1][2] or {}),
            provenance,
        )
