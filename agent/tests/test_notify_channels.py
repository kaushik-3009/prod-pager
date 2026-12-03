"""ntfy, email and Gitea outputs: config validation and the requests they send (offline)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from pageragent import notify
from pageragent.config import ConfigError, Notify, parse

REPORT: dict[str, Any] = {
    "summary": "payments-api pool exhausted — orders fails",  # non-ASCII on purpose
    "root_cause": {
        "service": "payments-api",
        "mechanism": "conn_pool_exhaustion",
        "explanation": "pool at 50/50",
    },
    "confidence": 0.8,
    "remediation": {
        "action_type": "restart",
        "target": "payments-api",
        "params": {},
        "rationale": "r",
        "evidence_refs": ["E1"],
    },
    "hypotheses": [],
    "timeline": [],
    "unknowns": [],
    "postmortem_md": "# PM",
}
ALERTS = [{"labels": {"alertname": "HighErrorRate", "service": "orders"}, "annotations": {}}]


def capture() -> tuple[list[httpx.Request], httpx.Client]:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.path.endswith("/issues"):
            return httpx.Response(201, json={"number": 7})
        return httpx.Response(200)

    return seen, httpx.Client(transport=httpx.MockTransport(handler))


def send(
    target: Notify, client: httpx.Client, status: str = "complete", report: Any = REPORT
) -> dict[str, Any]:
    [out] = notify.deliver(
        (target,),
        incident_id="i9",
        status=status,
        report=report,
        alerts=ALERTS,
        link="http://p/r/i9",
        http=client,
    )
    return out


def test_ntfy_sends_text_with_title_priority_link_and_token() -> None:
    seen, client = capture()
    out = send(Notify("ntfy", url="https://ntfy.example/t", token="tk"), client)
    req = seen[0]
    assert out == {"type": "ntfy", "ok": True, "detail": "HTTP 200"}
    assert (
        req.headers["Title"].startswith("Pager i9: payments-api") and req.headers["Click"] == "http://p/r/i9"
    )
    assert req.headers["Priority"] == "default" and req.headers["Authorization"] == "Bearer tk"
    assert "orders fails" in req.content.decode()
    seen2, client2 = capture()
    send(Notify("ntfy", url="https://ntfy.example/t"), client2, status="budget_exhausted", report=None)
    assert seen2[0].headers["Priority"] == "high" and "Authorization" not in seen2[0].headers


def test_gitea_opens_an_issue_with_the_full_report() -> None:
    seen, client = capture()
    out = send(Notify("gitea", url="https://git.example", repo="ops/incidents", token="gt"), client)
    assert out == {"type": "gitea", "ok": True, "detail": "HTTP 201 issue #7"}
    req = seen[0]
    assert str(req.url) == "https://git.example/api/v1/repos/ops/incidents/issues"
    assert req.headers["Authorization"] == "token gt"
    body = json.loads(req.content)
    assert body["title"].startswith("Pager i9:") and "## Proposed fix (needs human approval)" in body["body"]


def test_email_uses_starttls_login_and_reports_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            calls.append(("connect", host, port))

        def __enter__(self) -> FakeSMTP:
            return self

        def __exit__(self, *a: Any) -> None:
            calls.append(("quit",))

        def starttls(self) -> None:
            calls.append(("starttls",))

        def login(self, user: str, password: str) -> None:
            calls.append(("login", user, password))

        def send_message(self, msg: Any) -> dict[str, Any]:
            calls.append(("send", msg["Subject"], msg["To"]))
            return {"b@x.io": (550, b"no")}  # one recipient refused

    import smtplib

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    t = Notify(
        "email",
        smtp_host="mx",
        smtp_port=587,
        username="u",
        password="p",
        sender="pager@x.io",
        recipients=("a@x.io", "b@x.io"),
    )
    out = send(t, httpx.Client())
    assert out == {"type": "email", "ok": True, "detail": "sent to 1 of 2 recipients"}
    assert calls[:3] == [("connect", "mx", 587), ("starttls",), ("login", "u", "p")]
    assert calls[3][0] == "send" and calls[3][2] == "a@x.io, b@x.io"


def test_email_failure_is_reported_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    import smtplib

    def refuse(*a: Any, **k: Any) -> Any:
        raise ConnectionRefusedError("no smtp")

    monkeypatch.setattr(smtplib, "SMTP", refuse)
    out = send(Notify("email", smtp_host="mx", sender="p@x.io", recipients=("a@x.io",)), httpx.Client())
    assert out == {"type": "email", "ok": False, "detail": "ConnectionRefusedError"}


@pytest.mark.parametrize(
    "entry, message",
    [
        ({"type": "gitea", "url": "http://g", "repo": "noslash", "token_env": "T"}, "owner/name"),
        ({"type": "gitea", "url": "http://g", "repo": "a/b"}, "token"),
        ({"type": "email", "smtp_host": "mx", "from": "p@x.io", "to": []}, "to must"),
        ({"type": "email", "smtp_host": "mx", "from": "nope", "to": ["a@x.io"]}, "from must"),
        ({"type": "email", "smtp_host": "mx;rm", "from": "p@x.io", "to": ["a@x.io"]}, "smtp_host"),
        ({"type": "ntfy", "url": "ntfy.sh/topic"}, "http"),
    ],
)
def test_channel_config_is_validated(entry: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse({"notify": [entry]}, env={"T": "x"})


def test_channel_secrets_come_from_env() -> None:
    cfg = parse(
        {
            "notify": [
                {"type": "ntfy", "url_env": "TOPIC", "token_env": "NT"},
                {"type": "gitea", "url": "http://g", "repo": "o/r", "token_env": "GT"},
                {
                    "type": "email",
                    "smtp_host": "mx",
                    "password_env": "PW",
                    "username": "u",
                    "from": "p@x.io",
                    "to": ["a@x.io"],
                },
            ]
        },
        env={"TOPIC": "https://ntfy.sh/secret-topic", "NT": "ntok", "GT": "gtok", "PW": "pw"},
    )
    ntfy, gitea, email = cfg.notify
    assert (ntfy.url, ntfy.token) == ("https://ntfy.sh/secret-topic", "ntok")
    assert gitea.token == "gtok" and email.password == "pw" and email.recipients == ("a@x.io",)


def test_gitlab_opens_an_issue_in_a_subgroup_project_with_labels() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(201, json={"iid": 3, "web_url": "https://gl/ops/sre/incidents/-/issues/3"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    target = Notify(
        "gitlab", url="https://gl", repo="ops/sre/incidents", token="glpat", labels=("pager", "p1")
    )
    assert send(target, client) == {"type": "gitlab", "ok": True, "detail": "HTTP 201 issue #3"}
    req = seen[0]
    assert req.url.raw_path == b"/api/v4/projects/ops%2Fsre%2Fincidents/issues"
    assert req.headers["PRIVATE-TOKEN"] == "glpat"
    body = json.loads(req.content)
    assert body["labels"] == "pager,p1" and "## Postmortem draft" in body["description"]
    assert body["description"].rstrip().endswith("Full report: http://p/r/i9")


def test_gitlab_config_and_repo_rules() -> None:
    cfg = parse(
        {"notify": [{"type": "gitlab", "repo": "ops/sre/incidents", "token_env": "T"}]}, env={"T": "glpat"}
    )
    [t] = cfg.notify
    assert (t.url, t.repo, t.token, t.labels) == (
        "https://gitlab.com",
        "ops/sre/incidents",
        "glpat",
        ("pager",),
    )
    for bad, match in (
        ({"type": "gitlab", "repo": "nogroup", "token_env": "T"}, "project path"),
        ({"type": "gitlab", "repo": "a/../b", "token_env": "T"}, "project path"),
        ({"type": "gitlab", "repo": "a/b"}, "token_env"),
        ({"type": "gitlab", "repo": "a/b", "token_env": "T", "labels": ["a,b"]}, "labels"),
    ):
        with pytest.raises(ConfigError, match=match):
            parse({"notify": [bad]}, env={"T": "x"})
    # Gitea and GitHub issue targets stay owner/name only (no subgroups)
    for kind in ("gitea", "github"):
        with pytest.raises(ConfigError, match="owner/name"):
            parse(
                {"notify": [{"type": kind, "url": "https://g", "repo": "a/b/c", "token_env": "T"}]},
                env={"T": "x"},
            )


def test_issue_bodies_leave_the_headline_to_the_issue_title() -> None:
    seen, client = capture()
    send(Notify("gitea", url="https://git.example", repo="ops/incidents", token="gt"), client)
    body = json.loads(seen[0].content)["body"]
    assert body.startswith("## Alerts") and not body.startswith("# Pager")
    assert notify.markdown("i9", "complete", REPORT, ALERTS).startswith("# Pager i9:")  # file reports keep it
