"""Build site/data/*.json from the committed E14 study archive.

Every number on the site comes from this script's output, and this script reads
only the raw archive and the fault catalogue. Run:

    .venv/bin/python scripts/site_data.py
"""

from __future__ import annotations

import json
import re
import tarfile
from pathlib import Path
from typing import Any

from pagerbench.faults.catalog import BY_ID

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "evidence" / "m4-funding-stop-20261111.tar.gz"
# The archive's own scorecard predates the harmful-action fix; this one was
# rescored from the same archive with the current scorer.
SCORECARD = ROOT / "evidence" / "m4-funding-stop-20261111.rescored-scorecard.json"
RUN = "m4-release100-p2-20261111"
# Two recorded investigations shown in full: one right, one wrong.
STORIES = [("glm-tool_agent", "009-orders-bad-deploy-pricing"), ("glm-tool_agent", "029-db-lock-contention")]
OUT = ROOT / "site" / "data"

# Every E14 condition, in the order the README's results table uses.
CONDITIONS = [
    ("claude-tool_agent", "Claude Haiku 5.5", "Tool agent"),
    ("claude-no_runbooks", "Claude Haiku 5.5", "Tool agent, no runbooks"),
    ("glm-single_prompt", "GLM-5.3-flash", "Single prompt"),
    ("glm-tool_agent", "GLM-5.3-flash", "Tool agent"),
    ("glm-no_runbooks", "GLM-5.3-flash", "Tool agent, no runbooks"),
    ("claude-single_prompt", "Claude Haiku 5.5", "Single prompt"),
]
SHOWN = {c[0] for c in CONDITIONS}
TEXT_LIMIT = 1800

# The Phase 1 re-run (E22 + E24): both halves scored together with the current
# catalogue truth, so one convention applies to every condition (ADR-0004).
RERUN = ROOT / "evidence" / "p1-glm-ab-20261118.catalog-truth-scorecard.json"
RERUN_CONDITIONS = [
    ("glm-5.3-flash-single_prompt", "GLM-5.3-flash", "Single prompt"),
    ("glm-5.3-flash-tool_agent", "GLM-5.3-flash", "Tool agent"),
    ("glm-5.3-flash-tool_agent-no-runbooks", "GLM-5.3-flash", "Tool agent, no runbooks"),
]


def load(path: Path) -> dict[str, bytes]:
    """Read the files this script needs in one pass over the gzip stream."""
    wanted = re.compile(
        rf"^{RUN}/(physics/incidents/[^/]+/ground_truth\.json"
        rf"|conditions/[^/]+/incidents/[^/]+/agent/report\.json"
        + "".join(rf"|conditions/{c}/incidents/{i}/.*" for c, i in STORIES)
        + ")$"
    )
    files: dict[str, bytes] = {}
    with tarfile.open(path, "r|gz") as tar:
        for member in tar:
            if member.isfile() and wanted.match(member.name):
                fh = tar.extractfile(member)
                if fh:
                    files[member.name.removeprefix(RUN + "/")] = fh.read()
    return files


def read(files: dict[str, bytes], name: str) -> bytes:
    return files[name]


def rate(metric: dict[str, Any]) -> dict[str, Any]:
    ci = metric.get("wilson_95")
    return {
        "n": metric["numerator"],
        "of": metric["denominator"],
        "ci": [round(ci[0], 3), round(ci[1], 3)] if ci else None,
    }


def outcome(row: dict[str, Any]) -> str:
    if not row["schema_and_citations_valid"]:
        return "none"
    if row["agent_status"] != "complete":
        return "unscored"  # a forced report after the budget ran out; strict scoring skips it
    if row["rca_strict"]:
        return "strict"
    if row["service_correct"]:
        return "service"
    return "wrong"


def summary(score: dict[str, Any], shown: list[tuple[str, str, str]] = CONDITIONS) -> dict[str, Any]:
    groups = {g["config"]["id"]: g["metrics"] for g in score["groups"]}
    conditions = []
    for cid, model, strategy in shown:
        m = groups[cid]
        rc = m["report_counts"]
        dist = m["distributions"]
        conditions.append(
            {
                "id": cid,
                "model": model,
                "strategy": strategy,
                "strict": rate(m["rca_strict"]),
                "service": rate(m["service_correct"]),
                "remediation": rate(m["remediation_correct"]),
                "harmful": rate(m["harmful_action"]),
                "valid": rc["schema_and_citations_valid"],
                "attempts": m["attempts"],
                "status": m["agent_status_counts"],
                "cost_mean": round(dist["cost_usd"]["mean"], 5),
                "tool_calls_p50": dist["tool_calls"]["p50"] if dist["tool_calls"]["n"] else None,
                "ttd_p50": dist["ttd_s"]["p50"] if dist["ttd_s"]["n"] else None,
            }
        )
    first = groups[shown[0][0]]
    return {
        "counts": first["counts"],
        "detection_s": {k: first["distributions"]["detection_latency_s"][k] for k in ("p50", "p90", "n")},
        "conditions": conditions,
    }


def matrix(score: dict[str, Any], tar: dict[str, bytes]) -> list[dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for r in score["incidents"]:
        if r["status"] != "detected" or r["config"]["id"] not in SHOWN:
            continue
        cid = r["config"]["id"]
        inc = rows.setdefault(
            r["incident"],
            {
                "id": r["incident"],
                "fault": r["fault_id"],
                "detect_s": r["detection_latency_s"],
                "runs": {},
            },
        )
        rc = None
        raw = tar.get(f"conditions/{cid}/incidents/{r['incident']}/agent/report.json")
        if raw and r["schema_and_citations_valid"]:
            root = json.loads(raw).get("root_cause") or {}
            rc = [root.get("service"), root.get("mechanism")]
        inc["runs"][cid] = {
            "o": outcome(r),
            "harm": bool(r["harmful_action"]),
            "status": r["agent_status"],
            "cost": round(r["cost_usd"] or 0, 5),
            "tools": r["tool_calls"],
            "rc": rc,
        }
    for inc in rows.values():
        truth = json.loads(read(tar, f"physics/incidents/{inc['id']}/ground_truth.json"))
        inc["truth"] = [truth["service"], truth["mechanism"]]
    return sorted(rows.values(), key=lambda x: x["id"])


def story(tar: dict[str, bytes], score: dict[str, Any], cid: str, inc: str) -> dict[str, Any]:
    base = f"conditions/{cid}/incidents/{inc}"
    spec = json.loads(read(tar, f"{base}/spec.json"))
    result = json.loads(read(tar, f"{base}/result.json"))
    truth = json.loads(read(tar, f"{base}/ground_truth.json"))
    report = json.loads(read(tar, f"{base}/agent/report.json"))
    steps: list[dict[str, Any]] = []
    t0 = None
    for line in read(tar, f"{base}/agent/transcript.jsonl").decode().splitlines():
        e = json.loads(line)
        t0 = t0 or e["ts"]
        at = round(e["ts"] - t0, 1)
        if e["kind"] == "llm":
            say = [b["text"] for b in e["response"]["content"] if b["type"] == "text"]
            steps.append({"kind": "model", "at": at, "step": e["step"], "text": " ".join(say)})
        elif e["kind"] == "tool":
            text = e["text"]
            steps.append(
                {
                    "kind": "tool",
                    "at": at,
                    "id": e["evidence_id"],
                    "name": e["name"],
                    "input": e["input"],
                    "text": text[:TEXT_LIMIT] + ("\n…" if len(text) > TEXT_LIMIT else ""),
                }
            )
        elif e["kind"] == "report_attempt":
            steps.append(
                {
                    "kind": "report",
                    "at": at,
                    "attempt": e["attempt"],
                    "ok": e["ok"],
                    "error": (e["error"] or "")[:400],
                }
            )
        elif e["kind"] == "finish":
            usage = e["usage"]
            steps.append({"kind": "finish", "at": at, "status": e["status"]})
    fault = BY_ID[spec["fault_id"]]
    row = next(r for r in score["incidents"] if r["incident"] == inc and r["config"]["id"] == cid)
    return {
        "incident": inc,
        "condition": cid,
        "fault": {"id": fault.id, "title": fault.title},
        "decoys": [n["message"] + f" ({n['service']} deploy)" for n in spec["noise"]],
        "detect_s": result["detection_latency_s"],
        "first_alert": result["first_alert"],
        "truth": truth,
        "score": {
            "service": row["service_correct"],
            "mechanism": bool(row["field_mechanism"]),
            "fix": row["remediation_correct"],
            "harmful": bool(row["harmful_action"]),
            "strict": row["rca_strict"],
        },
        "usage": {
            "llm_calls": usage["llm_calls"],
            "tool_calls": usage["tool_calls"],
            "cost_usd": round(usage["cost_usd"], 4),
            "seconds": steps[-1]["at"],
        },
        "steps": steps,
        "report": report,
    }


def faults() -> list[dict[str, str]]:
    return [
        {
            "id": f.id,
            "title": f.title,
            "category": f.category,
            "service": f.truth.service,
            "mechanism": f.truth.mechanism.value,
        }
        for f in BY_ID.values()
    ]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tar = load(ARCHIVE)
    score = json.loads(SCORECARD.read_text())
    study = {
        "source": {"archive": ARCHIVE.name, "scorecard": SCORECARD.name, "evidence": "E14"},
        "summary": summary(score),
        "incidents": matrix(score, tar),
        "faults": faults(),
    }
    examples = [story(tar, score, c, i) for c, i in STORIES]
    outputs = [("study.json", study)] + [(f"incident-{e['incident'][:3]}.json", e) for e in examples]
    if RERUN.exists():
        card = json.loads(RERUN.read_text())
        rows = [r for r in card["incidents"] if r["config"] and r["config"]["id"] == RERUN_CONDITIONS[1][0]]
        rerun = {
            "source": {"scorecard": RERUN.name, "evidence": "E22, E24", "truth": card.get("truth_source")},
            "summary": summary(card, RERUN_CONDITIONS),
            "faults": sorted({r["fault_id"] for r in rows}),
        }
        outputs.append(("rerun.json", rerun))
    for name, data in outputs:
        (OUT / name).write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n")
        print(f"wrote site/data/{name}: {(OUT / name).stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
