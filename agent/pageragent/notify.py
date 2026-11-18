"""Deliver a finished investigation: a Markdown report file, a JSON webhook, or a
Slack-format incoming webhook (also accepted by Mattermost and others).

Delivery failures are reported, never raised: an investigation's report is
already on disk before any notification is attempted. Webhook URLs are secrets
and are never written to logs or results.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from .config import Notify

TIMEOUT_S = 10.0


def headline(incident_id: str, status: str, report: dict[str, Any] | None) -> str:
    if report is None:
        return f"Pager {incident_id}: no report ({status})"
    rc = report["root_cause"]
    return f"Pager {incident_id}: {rc['service']} / {rc['mechanism']} (confidence {report['confidence']:.2f})"


def markdown(
    incident_id: str, status: str, report: dict[str, Any] | None, alerts: list[dict[str, Any]]
) -> str:
    lines = [f"# {headline(incident_id, status, report)}", ""]
    lines += ["## Alerts", ""]
    for a in alerts:
        lb = a.get("labels", {})
        summary = a.get("annotations", {}).get("summary", "")
        lines.append(f"- {lb.get('alertname', '?')} service={lb.get('service', '-')} {summary}".rstrip())
    if report is None:
        lines += ["", f"The investigation ended with status `{status}` and no accepted report."]
        return "\n".join(lines) + "\n"
    rc, rem = report["root_cause"], report["remediation"]
    lines += [
        "",
        "## Summary",
        "",
        report["summary"],
        "",
        "## Root cause",
        "",
        f"`{rc['service']}`, {rc['mechanism']}: {rc['explanation']}",
        "",
        f"Status `{status}`, confidence {report['confidence']:.2f}.",
        "",
        "## Proposed fix (needs human approval)",
        "",
        f"`{rem['action_type']}` on `{rem['target']}`: {rem['rationale']}"
        f" (evidence {', '.join(rem['evidence_refs'])})",
        "",
        "## Hypotheses",
        "",
    ]
    for h in report["hypotheses"]:
        cites = ", ".join(h["evidence_for"]) or "-"
        against = ", ".join(h["evidence_against"]) or "-"
        lines.append(
            f"- [{h['status']}] {h['service']} / {h['mechanism']}: {h['statement']}"
            f" (for {cites}; against {against})"
        )
    if report.get("unknowns"):
        lines += ["", "## Not checked", ""] + [f"- {u}" for u in report["unknowns"]]
    lines += ["", "## Postmortem draft", "", report["postmortem_md"]]
    return "\n".join(lines) + "\n"


def chat_text(incident_id: str, status: str, report: dict[str, Any] | None, link: str | None) -> str:
    """A short message that renders the same in Slack, Mattermost and plain text."""
    lines = [headline(incident_id, status, report)]
    if report is not None:
        rem = report["remediation"]
        lines += [
            report["summary"][:600],
            f"Proposed fix (needs approval): {rem['action_type']} {rem['target']}",
        ]
    if link:
        lines.append(f"Full report: {link}")
    return "\n".join(lines)


def deliver(
    targets: tuple[Notify, ...],
    *,
    incident_id: str,
    status: str,
    report: dict[str, Any] | None,
    alerts: list[dict[str, Any]],
    link: str | None = None,
    http: httpx.Client | None = None,
) -> list[dict[str, Any]]:
    """Send to every target; return one {type, ok, detail} per target (no URLs)."""
    client = http or httpx.Client(timeout=TIMEOUT_S)
    results = []
    for t in targets:
        try:
            if t.type == "file":
                path = Path(t.dir or "pager-reports") / f"{incident_id}.md"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(markdown(incident_id, status, report, alerts))
                results.append({"type": "file", "ok": True, "detail": str(path)})
                continue
            if t.type == "slack":
                body: dict[str, Any] = {"text": chat_text(incident_id, status, report, link)}
            else:
                body = {
                    "incident_id": incident_id,
                    "status": status,
                    "headline": headline(incident_id, status, report),
                    "report": report,
                    "alerts": alerts,
                    "link": link,
                }
            r = client.post(t.url or "", json=body)
            results.append({"type": t.type, "ok": r.status_code < 300, "detail": f"HTTP {r.status_code}"})
        except (httpx.HTTPError, OSError) as e:
            results.append({"type": t.type, "ok": False, "detail": type(e).__name__})
    return results
