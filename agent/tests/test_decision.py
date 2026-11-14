import json
import sqlite3
from pathlib import Path

import pytest

from pageragent import decision


def agent_dir(tmp_path):
    fixture = Path(__file__).parent / "fixtures"
    path = tmp_path / "agent"
    path.mkdir()
    report = json.loads((fixture / "morph-flag-expected.json").read_text())["report"]
    (path / "report.json").write_text(json.dumps(report))
    (path / "transcript.jsonl").write_bytes((fixture / "morph-flag.jsonl").read_bytes())
    return path


def test_offline_payload_uses_only_cited_evidence(tmp_path):
    source = agent_dir(tmp_path)
    out = tmp_path / "review"
    decision.run(source, out, live=False, max_cost_usd=0.005)
    request = json.loads((out / "request.json").read_text())
    assert request["model"] == "liquid/d1.1"
    assert request["provider"] == {"order": ["Liquid"], "allow_fallbacks": False}
    assert {item["id"] for item in request["state"]["cited_evidence"]} == {"E3", "E9", "E6", "E8"}
    assert "remediation" not in request["state"]["report"]
    assert not (out / "request.sqlite").exists()
    with pytest.raises(FileExistsError):
        decision.run(source, out, live=False, max_cost_usd=0.005)


def test_unknown_charge_retained_on_transport_failure(tmp_path, monkeypatch):
    source = agent_dir(tmp_path)

    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, *args, **kwargs):
            raise TimeoutError("simulated transport timeout")

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(decision.httpx, "Client", Client)
    out = tmp_path / "review"
    with pytest.raises(TimeoutError):
        decision.run(source, out, live=True, max_cost_usd=0.005)
    with sqlite3.connect(out / "request.sqlite") as db:
        assert db.execute("SELECT state,reserved_usd,cost_usd FROM request").fetchone() == (
            "unknown",
            0.005,
            None,
        )
    assert not (out / "review.json").exists()


def test_typed_answer_and_missing_cost():
    result, cost = decision.parse_response(
        {
            "model": "liquid/d1.1",
            "provider": "Liquid",
            "answers": {
                "evidence_review": {
                    "type": "choice",
                    "choice": "needs_more_investigation",
                    "probabilities": {"supported": 0.2, "needs_more_investigation": 0.8},
                    "confidence": 0.6,
                }
            },
            "usage": {"input_tokens": 50, "output_tokens": 0},
        }
    )
    assert result["advisory_only"] and result["assessment"] == "needs_more_investigation" and cost is None
    with pytest.raises(ValueError):
        decision.parse_response({"model": "liquid/d1.1", "provider": "Other"})


def test_measured_charge_persists_even_if_above_bound(tmp_path, monkeypatch):
    source = agent_dir(tmp_path)

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "model": "liquid/d1.1",
                "provider": "Liquid",
                "answers": {
                    "evidence_review": {
                        "type": "choice",
                        "choice": "supported",
                        "probabilities": {"supported": 0.8, "needs_more_investigation": 0.2},
                        "confidence": 0.6,
                    }
                },
                "usage": {"input_tokens": 100, "output_tokens": 0, "cost": 0.006},
            }

    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, *args, **kwargs):
            return Response()

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(decision.httpx, "Client", Client)
    out = tmp_path / "review"
    with pytest.raises(ValueError, match="exceeds"):
        decision.run(source, out, live=True, max_cost_usd=0.005)
    with sqlite3.connect(out / "request.sqlite") as db:
        assert db.execute("SELECT state,cost_usd FROM request").fetchone() == ("measured", 0.006)
    assert not (out / "review.json").exists()


def test_many_citations_are_validated_and_labeled_partial(tmp_path):
    source = agent_dir(tmp_path)
    path = source / "report.json"
    report = json.loads(path.read_text())
    report["remediation"]["evidence_refs"] = [f"E{i}" for i in range(1, 13)]
    path.write_text(json.dumps(report))
    payload, metadata = decision.prepare(source)
    assert len(payload["state"]["cited_evidence"]) == 8
    assert metadata["omitted_reference_count"] == 4 and metadata["partial_evidence"]
    report["remediation"]["evidence_refs"].append("E999")
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="absent"):
        decision.prepare(source)


def test_invalid_response_preserves_reported_cost(tmp_path, monkeypatch):
    source = agent_dir(tmp_path)

    class Response:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {
                "model": "wrong-model",
                "usage": {"cost": 0.0003},
                "id": "gen-abc",
                "debug": "test-key /settings/keys/abcdefghijklmnopqrstuvwx",
            }

    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, *args, **kwargs):
            return Response()

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(decision.httpx, "Client", Client)
    out = tmp_path / "review"
    with pytest.raises(ValueError):
        decision.run(source, out, live=True, max_cost_usd=0.005)
    with sqlite3.connect(out / "request.sqlite") as db:
        assert db.execute("SELECT state,cost_usd FROM request").fetchone() == ("invalid_response", 0.0003)
    assert (out / "request.json").exists() and not (out / "review.json").exists()
    receipt_text = (out / "response.json").read_text()
    receipt = json.loads(receipt_text)
    assert receipt["http_status"] == 200 and receipt["body"]["id"] == "gen-abc"
    assert "test-key" not in receipt_text and "abcdefghijklmnopqrstuvwx" not in receipt_text
    assert (
        json.loads((out / "validation.json").read_text())["category"]
        == "unexpected decision model or provider"
    )


def test_batch_cap_and_no_retry(tmp_path, monkeypatch):
    import runpy

    module = runpy.run_path(str(Path(__file__).parents[2] / "scripts" / "review_campaign.py"))
    campaign = module["campaign"]
    first = agent_dir(tmp_path)
    second = tmp_path / "second"
    second.mkdir()
    (second / "report.json").write_bytes((first / "report.json").read_bytes())
    (second / "transcript.jsonl").write_bytes((first / "transcript.jsonl").read_bytes())
    selection = tmp_path / "selected.json"
    selection.write_text(json.dumps([str(first), str(second)]))
    prior = tmp_path / "prior.sqlite"
    with sqlite3.connect(prior) as db:
        db.execute("CREATE TABLE request(state TEXT,reserved_usd REAL,cost_usd REAL)")
        db.execute("INSERT INTO request VALUES('measured',0.245,0.245)")
    calls = []

    def failed(source, out, **kwargs):
        calls.append(source)
        raise TimeoutError

    monkeypatch.setattr(decision, "run", failed)
    out = tmp_path / "batch"
    result = campaign(selection, out, [prior], resume=False, live=True)
    assert len(calls) == 1 and result["charged_or_reserved_usd"] == pytest.approx(0.25)
    result = campaign(selection, out, [prior], resume=True, live=True)
    assert len(calls) == 1 and len(result["reviews"]) == 1


def test_verified_canonical_model_and_reject_other_versions():
    response = {
        "model": "liquid/d1.1-20261027",
        "provider": "Liquid",
        "answers": {
            "evidence_review": {
                "type": "choice",
                "choice": "supported",
                "probabilities": {
                    "supported": 0.9622172908761757,
                    "needs_more_investigation": 0.03778270912382429,
                },
                "confidence": 0.9244345817523514,
            }
        },
        "usage": {"input_tokens": 1828, "output_tokens": 0, "cost": 0.00003656},
    }
    result, cost = decision.parse_response(response)
    assert result["model"] == "liquid/d1.1-20261027" and result["requested_model"] == "liquid/d1.1"
    assert result["probabilities"]["supported"] == 0.9622172908761757 and cost == 0.00003656
    response["model"] = "liquid/d1.1-20261028"
    with pytest.raises(ValueError, match="model or provider"):
        decision.parse_response(response)
    response["model"] = "liquid/d1.1-20261027"
    response["provider"] = "Other"
    with pytest.raises(ValueError, match="model or provider"):
        decision.parse_response(response)
