import json
import sqlite3
from pathlib import Path

import pytest

from pagerops.actions import Actions

REPORT_FIXTURE = Path(__file__).parent / "fixtures" / "report-flag-new-pricing.json"


class Adapter:
    def __init__(self):
        self.calls = 0

    def check(self, action):
        pass

    def apply(self, action):
        self.calls += 1


def proposal(store):
    return store.propose("incident", "orders", ["E1"], {"E1"}, 42, 41, "v1.0.0", {})


def test_approval_and_at_most_once(tmp_path):
    store = Actions(tmp_path / "actions.db")
    action = proposal(store)
    adapter = Adapter()
    with pytest.raises(ValueError):
        store.execute(action, adapter, execute=True)
    store.decide(action, "operator", True)
    assert store.execute(action, adapter).startswith("dry-run")
    assert adapter.calls == 0
    store.execute(action, adapter, execute=True)
    assert adapter.calls == 1
    with pytest.raises(ValueError):
        store.execute(action, adapter, execute=True)
    with sqlite3.connect(store.path) as db:
        assert [row[0] for row in db.execute("select event from action_log order by seq")] == [
            "proposed",
            "approved",
            "executing",
            "executed",
        ]


def test_interrupted_execution_is_not_retried(tmp_path):
    store = Actions(tmp_path / "actions.db")
    action = proposal(store)
    store.decide(action, "operator", True)

    class Crash(Adapter):
        def apply(self, action):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        store.execute(action, Crash(), execute=True)
    assert store.get(action)["status"] == "executing"
    with pytest.raises(ValueError):
        store.execute(action, Adapter(), execute=True)


def test_invalid_evidence_and_rejection(tmp_path):
    store = Actions(tmp_path / "actions.db")
    with pytest.raises(ValueError):
        store.propose("incident", "orders", ["E2"], {"E1"}, 42, 41, "v1.0.0", {})
    action = proposal(store)
    store.decide(action, "operator", False)
    with pytest.raises(ValueError):
        store.execute(action, Adapter(), execute=True)


def test_tampered_payload_and_approval_are_rejected(tmp_path):
    store = Actions(tmp_path / "actions.db")
    action = proposal(store)
    store.decide(action, "operator", True)
    with sqlite3.connect(store.path) as db:
        db.execute("update actions set payload=replace(payload, 'orders', 'payments')")
    with pytest.raises(ValueError):
        store.execute(action, Adapter(), execute=True)


def test_expired_approval_rejected(tmp_path, monkeypatch):
    store = Actions(tmp_path / "actions.db")
    action = proposal(store)
    store.decide(action, "operator", True, ttl=1)
    monkeypatch.setattr("pagerops.actions.time.time", lambda: 10**12)
    with pytest.raises(ValueError):
        store.execute(action, Adapter(), execute=True)


def test_concurrent_claim_executes_only_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Lock

    store = Actions(tmp_path / "actions.db")
    action = proposal(store)
    store.decide(action, "operator", True)
    barrier = Barrier(2)
    lock = Lock()
    calls = []

    class ConcurrentAdapter:
        def check(self, action):
            barrier.wait(timeout=5)

        def apply(self, action):
            with lock:
                calls.append(action["id"])

    def run():
        try:
            store.execute(action, ConcurrentAdapter(), execute=True)
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run(), range(2)))
    assert sorted(results) == [False, True]
    assert calls == [action]


def test_stale_precondition_never_claims_action(tmp_path):
    store = Actions(tmp_path / "actions.db")
    action = proposal(store)
    store.decide(action, "operator", True)

    class Stale(Adapter):
        def check(self, action):
            raise ValueError("deploy precondition changed")

    with pytest.raises(ValueError, match="precondition"):
        store.execute(action, Stale(), execute=True)
    assert store.get(action)["status"] == "approved"


def test_web_auth_origin_and_replay(tmp_path):
    import http.client
    import json
    from threading import Thread

    from pagerops.web import make_server

    store = Actions(tmp_path / "web.db")
    action = store.propose(
        "incident", "orders", ["E1"], {"E1"}, 42, 41, "v1.0.0", {"PASSWORD": "private-value"}
    )
    server = make_server(store, Adapter(), "test-token-secret-value-long-enough", port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_port
    host = f"127.0.0.1:{port}"

    def request(method, path, headers=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        result = response.status, response.read()
        conn.close()
        return result

    try:
        assert request("GET", "/api/actions")[0] == 403
        auth = {"Authorization": "Bearer test-token-secret-value-long-enough"}
        status, payload = request("GET", "/api/actions", auth)
        assert status == 200 and b"private-value" not in payload
        assert json.loads(payload)["execution_enabled"] is False
        assert request("GET", "/api/actions", {**auth, "Host": "evil.test"})[0] == 403
        headers = {**auth, "Content-Type": "application/json"}
        path = f"/api/actions/{action}/approve"
        data = json.dumps({"principal": "automated demo operator"})
        assert request("POST", path, headers, data)[0] == 403
        headers["Origin"] = f"http://{host}"
        assert request("POST", path, headers, data)[0] == 200
        assert request("POST", path, headers, data)[0] == 400
        assert store.get(action)["principal"] == "automated demo operator"
        with sqlite3.connect(store.path) as db:
            db.execute(
                "UPDATE actions SET result=? WHERE id=?",
                ("database postgresql://user:exception-secret@host/db", action),
            )
        code, data = request("GET", "/api/actions", auth)
        assert code == 200 and b"exception-secret" not in data
        assert "exception-secret" in store.get(action)["result"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_action_files_require_private_permissions(tmp_path):
    from pagerops.web import token_file

    path = tmp_path / "journal.db"
    Actions(path)
    token = tmp_path / "web-token"
    token_file(token)
    assert path.stat().st_mode & 0o777 == 0o600
    assert (tmp_path / "journal.db.key").stat().st_mode & 0o777 == 0o600
    assert token.stat().st_mode & 0o777 == 0o600
    path.chmod(0o644)
    with pytest.raises(ValueError, match="private regular file"):
        Actions(path)
    path.chmod(0o600)
    token.chmod(0o644)
    with pytest.raises(ValueError, match="private regular file"):
        token_file(token)
    tmp_path.chmod(0o755)
    with pytest.raises(ValueError, match="private directory"):
        Actions(path)


def test_report_proposal_rejects_missing_citations_and_unsupported_actions(tmp_path):
    import json

    from pagerops.proposal import read_report

    report = json.loads(REPORT_FIXTURE.read_text())
    report_path = tmp_path / "report.json"
    transcript = tmp_path / "transcript.jsonl"
    run = tmp_path / "run.json"
    run.write_text(json.dumps({"incident_id": "test", "status": "complete"}))
    report_path.write_text(json.dumps(report))
    transcript.write_text("")
    with pytest.raises(ValueError, match="cited evidence"):
        read_report(report_path, transcript, run, False)
    transcript.write_text(
        "\n".join(json.dumps({"kind": "tool", "evidence_id": f"E{i}"}) for i in range(1, 100))
    )
    with transcript.open("a") as f:
        f.write(
            "\n"
            + json.dumps(
                {
                    "kind": "llm",
                    "response": {"content": [{"type": "tool_use", "name": "submit_report", "input": report}]},
                }
            )
        )
        f.write("\n" + json.dumps({"kind": "report_attempt", "ok": True}))
        f.write("\n" + json.dumps({"kind": "finish", "status": "complete"}))
    with pytest.raises(ValueError, match="only rollback"):
        read_report(report_path, transcript, run, False)
    run.write_text(json.dumps({"incident_id": "test", "status": "budget_exhausted"}))
    with pytest.raises(ValueError, match="budget exhaustion"):
        read_report(report_path, transcript, run, False)


def test_proposal_version_constraints_are_bound_to_ledger(tmp_path, monkeypatch):
    import json
    from contextlib import nullcontext

    from pagerops.proposal import excerpt, propose_from_report, redact_config
    from pagerops.web import review_row

    values = [
        "postgresql://user:password@host/db",
        "redis://:password@host/0",
        "postgresql://user:pass@word@host/db",
        "Authorization: Bearer test-secret",
        "Bearer other-secret",
    ]
    for value in values:
        for result in (excerpt(value), redact_config({"DATABASE_URL": value})["DATABASE_URL"]):
            assert "password" not in result and "test-secret" not in result
            assert "other-secret" not in result and "pass@word" not in result
    legacy = {
        "payload": json.dumps(
            {
                "previous_config": {"DATABASE_URL": values[0]},
                "provenance": {"review_json": json.dumps({"summary": values[3]})},
            }
        )
    }
    projected = json.dumps(review_row(legacy))
    assert "password" not in projected and "test-secret" not in projected

    report = json.loads(REPORT_FIXTURE.read_text())
    report["remediation"].update(action_type="rollback", target="orders", params={"to_version": "v1.0.0"})
    report_path, transcript, run = (tmp_path / "report.json", tmp_path / "transcript", tmp_path / "run.json")
    transcript.write_text(
        "\n".join(json.dumps({"kind": "tool", "evidence_id": f"E{i}"}) for i in range(1, 100))
    )
    run.write_text(json.dumps({"incident_id": "test", "status": "complete"}))

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, *args):
            return self

        def fetchall(self):
            return [
                (42, "v1.4.0", {"API_KEY": "secret-current"}),
                (41, "v1.0.0", {"password": "secret-previous"}),
            ]

    monkeypatch.setattr("pagerops.proposal.deploys.control_lock", nullcontext)
    monkeypatch.setattr("pagerops.proposal.psycopg.connect", lambda *args, **kwargs: Connection())
    store = Actions(tmp_path / "actions.db")

    def propose(params):
        report["remediation"]["params"] = params
        report_path.write_text(json.dumps(report))
        events = [json.dumps({"kind": "tool", "evidence_id": f"E{i}"}) for i in range(1, 100)]
        events += [
            json.dumps(
                {
                    "kind": "llm",
                    "response": {"content": [{"type": "tool_use", "name": "submit_report", "input": report}]},
                }
            ),
            json.dumps({"kind": "report_attempt", "ok": True}),
            json.dumps({"kind": "finish", "status": "complete"}),
        ]
        transcript.write_text("\n".join(events))
        return propose_from_report(store, Adapter(), report_path, transcript, run)

    for params in (
        {},
        {"to_version": "v1.0.0"},
        {"from_version": "v1.4.0", "to_version": "v1.0.0"},
        {"from": "v1.4.0", "to": "v1.0.0"},
    ):
        action = propose(params)
        payload = json.loads(store.get(action)["payload"])
        assert json.loads(payload["provenance"]["report_version_constraints"]) == params
        assert payload["previous_version"] == "v1.0.0"
        review = json.loads(payload["provenance"]["review_json"])
        assert review["current_config"]["API_KEY"] == "[REDACTED]"
        assert review["previous_config"]["password"] == "[REDACTED]"
        assert review["current_version"] == "v1.4.0"
        assert all(item["id"] in report["remediation"]["evidence_refs"] for item in review["evidence"])
    action = propose({})
    report["summary"] = "different investigation"
    report_path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="does not match accepted"):
        propose_from_report(store, Adapter(), report_path, transcript, run)
    store.decide(action, "operator", True)
    with sqlite3.connect(store.path) as db:
        db.execute("UPDATE actions SET payload=replace(payload, 'v1.4.0', 'v1.5.0') WHERE id=?", (action,))
    with pytest.raises(ValueError, match="payload changed"):
        store.execute(action, Adapter(), execute=True)
    for params in (
        {"from_version": "v1.3.0"},
        {"to_version": "v1.1.0"},
        {"to": "v1.0.0", "to_version": "v1.0.0"},
        {"unexpected": "x"},
    ):
        with pytest.raises(ValueError):
            propose(params)


def test_cli_help_names_program_and_every_subcommand(monkeypatch, capsys):
    from pagerops.__main__ import main

    monkeypatch.setattr("sys.argv", ["anything", "--help"])
    with pytest.raises(SystemExit):
        main()
    out = capsys.readouterr().out
    assert out.startswith("usage: pagerops ")
    for name in ("show", "approve", "reject", "execute", "reconcile", "propose", "serve"):
        line = next(line for line in out.splitlines() if line.strip().startswith(name + " "))
        assert len(line.split()) > 1, f"{name} has no help"


def test_track_record_bins_and_edges(tmp_path):
    from pagerops.calibration import track_record

    table = tmp_path / "t.json"
    table.write_text(
        json.dumps(
            {
                "bins": [
                    {"lo": 0.0, "hi": 0.7, "right": 1, "of": 4},
                    {"lo": 0.7, "hi": 1.0, "right": 3, "of": 4},
                ]
            }
        )
    )
    assert track_record(0.85, table)["right"] == 3
    assert track_record(1.0, table)["of"] == 4 and track_record(1.0, table)["lo"] == 0.7
    assert track_record(0.2, table)["right"] == 1
    for bad in (None, True, "0.9", float("nan"), -0.1, 1.5):
        assert track_record(bad, table) is None
    assert track_record(0.5, tmp_path / "missing.json") is None


def test_committed_track_record_matches_the_evidence():
    from pagerops.calibration import TABLE, track_record

    rec = track_record(0.85)
    bins = json.loads(TABLE.read_text())["bins"]
    assert rec is not None and (rec["right"], rec["of"]) == next(
        (b["right"], b["of"]) for b in bins if b["lo"] == 0.8
    )
