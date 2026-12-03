"""PagerDuty, Opsgenie, Datadog inputs; Teams, Discord, GitHub, Jira, PagerDuty-note outputs; webhook auth.

The vendor payloads here are written from each vendor's published documentation, not
captured from the live services, which this project has no accounts for. They check
that Pager speaks the documented format; the changelog marks these integrations
"untested against the live service".
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest

from pageragent import alerts, notify, service
from pageragent.config import ConfigError, Notify, parse

PD_TRIGGERED = {
    "event": {
        "id": "01DEN0V2VIFEN5871PQGX72URP",
        "event_type": "incident.triggered",
        "resource_type": "incident",
        "occurred_at": "2026-11-19T10:00:00.000Z",
        "data": {
            "id": "PGR0VU2",
            "type": "incident",
            "title": "Checkout error rate above 5%",
            "status": "triggered",
            "urgency": "high",
            "service": {"id": "PF9KMXH", "summary": "checkout-api", "type": "service_reference"},
            "priority": {"id": "PSO75BM", "summary": "P1"},
            "html_url": "https://acme.pagerduty.com/incidents/PGR0VU2",
        },
    }
}
OPSGENIE_CREATE = {
    "action": "Create",
    "alert": {
        "alertId": "70413a06-38d6-4c85-92b8-5ebc900d42e2",
        "message": "Database CPU above 90%",
        "tags": ["service:orders-db", "env:prod", "team-sre"],
        "entity": "orders-db",
        "priority": "P2",
        "createdAt": 1795072800000,
    },
    "source": {"name": "Prometheus", "type": "api"},
}
DATADOG = {  # Pager's payload template for Datadog webhooks (examples/datadog-webhook.json)
    "id": "7356471284419999999",
    "title": "[Triggered] High latency on payments",
    "alert_transition": "Triggered",
    "priority": "P2",
    "tags": "service:payments,env:prod,team:sre",
    "body": "p99 latency 2.4s over 5m",
    "link": "https://app.datadoghq.com/event/event?id=7356471284419999999",
    "date": "1795072800000",
}


# ---- inputs -----------------------------------------------------------------------


def test_pagerduty_triggered_becomes_one_alert_and_other_events_are_ignored() -> None:
    [a] = alerts.from_pagerduty(PD_TRIGGERED)
    assert a["labels"] == {
        "alertname": "Checkout error rate above 5%",
        "service": "checkout-api",
        "severity": "high",
        "priority": "P1",
        "pagerduty_incident": "PGR0VU2",
        "source": "pagerduty",
    }
    acked = {"event": {**PD_TRIGGERED["event"], "event_type": "incident.acknowledged"}}
    assert alerts.from_pagerduty(acked) == []
    with pytest.raises(alerts.AlertError):
        alerts.from_pagerduty({"messages": []})  # the old v2 format


def test_opsgenie_and_datadog_tags_become_labels() -> None:
    [og] = alerts.from_opsgenie(OPSGENIE_CREATE)
    assert (
        og["labels"]["service"] == "orders-db"
        and og["labels"]["env"] == "prod"
        and og["labels"]["priority"] == "P2"
    )
    assert alerts.from_opsgenie({**OPSGENIE_CREATE, "action": "Close"}) == []
    [dd] = alerts.from_datadog(DATADOG)
    assert dd["labels"]["alertname"] == "[Triggered] High latency on payments"
    assert (
        dd["labels"]["service"] == "payments" and dd["annotations"]["summary"] == "p99 latency 2.4s over 5m"
    )
    assert alerts.from_datadog({**DATADOG, "alert_transition": "Recovered"}) == []


def test_pagerduty_signature_verification() -> None:
    body = json.dumps(PD_TRIGGERED).encode()
    sig = hmac.new(b"whsec", body, hashlib.sha256).hexdigest()
    assert alerts.verify_pagerduty(body, f"v1={sig}", "whsec")
    assert alerts.verify_pagerduty(body, f"v1=deadbeef,v1={sig}", "whsec")  # rotation: any match
    assert not alerts.verify_pagerduty(body, f"v1={sig}", "other")
    assert not alerts.verify_pagerduty(body + b" ", f"v1={sig}", "whsec")
    assert not alerts.verify_pagerduty(body, None, "whsec")


# ---- server authentication --------------------------------------------------------


def serve(tmp: Path, token: str | None, pd_secret: str | None) -> tuple[str, ThreadingHTTPServer]:
    intake = service.Intake(cooldown_s=0)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), service.make_handler(intake, tmp, token, pd_secret))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{httpd.server_address[1]}", httpd


def post(url: str, body: bytes, headers: dict[str, str]) -> int:
    req = urllib.request.Request(url, data=body, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_webhooks_need_the_token_and_pagerduty_needs_its_signature(tmp_path: Path) -> None:
    base, httpd = serve(tmp_path, "s3cret", "whsec")
    am = json.dumps({"alerts": [{"labels": {"alertname": "A"}}]}).encode()
    pd = json.dumps(PD_TRIGGERED).encode()
    sig = "v1=" + hmac.new(b"whsec", pd, hashlib.sha256).hexdigest()
    try:
        assert post(base + "/alerts", am, {}) == 401
        assert post(base + "/alerts", am, {"Authorization": "Bearer wrong"}) == 401
        assert post(base + "/alerts", am, {"Authorization": "Bearer s3cret"}) == 202
        assert (
            post(base + "/alerts/datadog", json.dumps(DATADOG).encode(), {"X-Pager-Token": "s3cret"}) == 202
        )
        assert (
            post(base + "/alerts/opsgenie", json.dumps(OPSGENIE_CREATE).encode(), {"X-Pager-Token": "s3cret"})
            == 202
        )
        assert post(base + "/alerts/pagerduty", pd, {}) == 401
        assert post(base + "/alerts/pagerduty", pd, {"X-PagerDuty-Signature": sig}) == 202
        assert post(base + "/alerts/nagios", am, {"Authorization": "Bearer s3cret"}) == 404
        with pytest.raises(urllib.error.HTTPError, match="401"):
            urllib.request.urlopen(base + "/reports/x")
    finally:
        httpd.shutdown()


def test_listening_beyond_localhost_requires_a_token() -> None:
    with pytest.raises(ConfigError, match="token_env"):
        parse({"server": {"host": "0.0.0.0"}}, env={})
    cfg = parse({"server": {"host": "0.0.0.0", "token_env": "T"}}, env={"T": "x"})
    assert cfg.server.token == "x"


# ---- outputs ----------------------------------------------------------------------

REPORT: dict[str, Any] = {
    "summary": "checkout errors after a bad deploy @everyone",
    "root_cause": {"service": "checkout-api", "mechanism": "code_regression", "explanation": "e"},
    "confidence": 0.7,
    "remediation": {
        "action_type": "rollback",
        "target": "checkout-api",
        "params": {},
        "rationale": "r",
        "evidence_refs": ["E1"],
    },
    "hypotheses": [],
    "timeline": [],
    "unknowns": [],
    "postmortem_md": "# PM",
}


def send(
    t: Notify, alert_list: list[dict[str, Any]] | None = None
) -> tuple[dict[str, Any], list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.path.endswith("/issues"):
            return httpx.Response(201, json={"number": 42})
        if req.url.path.endswith("/rest/api/2/issue"):
            return httpx.Response(201, json={"key": "OPS-7"})
        return httpx.Response(202 if "webhook.office" in str(req.url) else 204)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    pd_alerts = alert_list if alert_list is not None else alerts.from_pagerduty(PD_TRIGGERED)
    [out] = notify.deliver(
        (t,),
        incident_id="i1",
        status="complete",
        report=REPORT,
        alerts=pd_alerts,
        link="http://p/r/i1",
        http=client,
    )
    return out, seen


def test_teams_sends_an_adaptive_card_with_a_link() -> None:
    out, [req] = send(Notify("teams", url="https://acme.webhook.office.com/workflows/x"))
    card = json.loads(req.content)["attachments"][0]
    assert out["ok"] and card["contentType"] == "application/vnd.microsoft.card.adaptive"
    assert card["content"]["body"][0]["text"].startswith("Pager i1: checkout-api")
    assert card["content"]["actions"] == [
        {"type": "Action.OpenUrl", "title": "Full report", "url": "http://p/r/i1"}
    ]


def test_discord_never_pings_and_stays_under_the_limit() -> None:
    long = {**REPORT, "summary": "x" * 5000}
    seen: list[httpx.Request] = []
    client = httpx.Client(transport=httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(204)))
    notify.deliver(
        (Notify("discord", url="https://discord.com/api/webhooks/1/t"),),
        incident_id="i",
        status="complete",
        report=long,
        alerts=[],
        http=client,
    )
    body = json.loads(seen[0].content)
    assert body["allowed_mentions"] == {"parse": []} and len(body["content"]) <= 2000


def test_github_and_jira_open_issues_with_the_documented_auth() -> None:
    out, [req] = send(Notify("github", url="https://api.github.com", repo="acme/incidents", token="ghp_x"))
    assert out == {"type": "github", "ok": True, "detail": "HTTP 201 issue #42"}
    assert str(req.url) == "https://api.github.com/repos/acme/incidents/issues"
    assert (
        req.headers["Authorization"] == "Bearer ghp_x" and req.headers["X-GitHub-Api-Version"] == "2022-11-28"
    )
    out, [req] = send(
        Notify("jira", url="https://acme.atlassian.net", project="OPS", sender="bot@acme.io", token="jt")
    )
    assert out == {"type": "jira", "ok": True, "detail": "HTTP 201 OPS-7"}
    fields = json.loads(req.content)["fields"]
    assert fields["project"] == {"key": "OPS"} and fields["issuetype"] == {"name": "Task"}
    assert req.headers["Authorization"].startswith("Basic ")


def test_pagerduty_note_goes_to_the_triggering_incident_only() -> None:
    t = Notify("pagerduty_note", url="https://api.pagerduty.com", sender="oncall@acme.io", token="pdk")
    out, [req] = send(t)
    assert out["ok"] and str(req.url) == "https://api.pagerduty.com/incidents/PGR0VU2/notes"
    assert req.headers["Authorization"] == "Token token=pdk" and req.headers["From"] == "oncall@acme.io"
    assert "checkout-api" in json.loads(req.content)["note"]["content"]
    out, seen = send(t, alert_list=[{"labels": {"alertname": "A"}, "annotations": {}}])
    assert out == {
        "type": "pagerduty_note",
        "ok": False,
        "detail": "skipped: the alert did not come from PagerDuty",
    }
    assert seen == []


@pytest.mark.parametrize(
    "entry, message",
    [
        ({"type": "github", "repo": "acme/x"}, "token_env"),
        (
            {"type": "jira", "url": "https://j", "project": "ops", "email": "a@b.c", "token_env": "T"},
            "project key",
        ),
        ({"type": "jira", "url": "https://j", "project": "OPS", "email": "nope", "token_env": "T"}, "email"),
        ({"type": "pagerduty_note", "token_env": "T"}, "from"),
        ({"type": "teams"}, "url"),
    ],
)
def test_vendor_output_config_is_validated(entry: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse({"notify": [entry]}, env={"T": "x"})
