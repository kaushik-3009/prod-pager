"""Hermetic tests for the investigation loop in pageragent.graph.

Every LLM response is scripted (ScriptedModel) and every tool is a local fake,
so these run without network, Docker or live services.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pageragent.graph import (
    REPORT_TOOL,
    Budget,
    Investigator,
    RequestInterrupted,
    Transcript,
    initial_state,
    run,
    run_single,
)
from pageragent.llm import ScriptedModel
from pageragent.tools.base import MAX_TEXT_CHARS, Tool, ToolResult

METRICS_SCHEMA: dict[str, Any] = {"type": "object", "properties": {"q": {"type": "string"}}}
EMPTY_SCHEMA: dict[str, Any] = {"type": "object", "properties": {}}


def usage(
    input_tokens: int = 100,
    output_tokens: int = 20,
    cache_read: int = 0,
    cache_creation: int = 0,
) -> dict[str, int]:
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read_input_tokens": cache_read,
        "cache_creation_input_tokens": cache_creation,
    }


def response(*blocks: dict[str, Any], u: dict[str, int] | None = None) -> dict[str, Any]:
    stop = "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn"
    return {
        "content": list(blocks),
        "stop_reason": stop,
        "model": "scripted",
        "usage": u or usage(),
    }


def text(t: str) -> dict[str, Any]:
    return {"type": "text", "text": t}


def tool_call(q: str, tid: str = "tu1", name: str = "metrics") -> dict[str, Any]:
    return {"type": "tool_use", "id": tid, "name": name, "input": {"q": q}}


def submit(report: dict[str, Any] | None = None, tid: str = "rep1") -> dict[str, Any]:
    return {
        "type": "tool_use",
        "id": tid,
        "name": REPORT_TOOL,
        "input": VALID_REPORT if report is None else report,
    }


VALID_REPORT: dict[str, Any] = {
    "summary": "orders list endpoint slow after deploy",
    "timeline": [{"ts": "2026-11-06T10:00:00Z", "event": "p99 latency rose"}],
    "hypotheses": [
        {
            "service": "postgres",
            "mechanism": "missing_index",
            "statement": "orders.customer_id has no index",
            "evidence_for": ["E1"],
            "evidence_against": [],
            "status": "confirmed",
        }
    ],
    "root_cause": {
        "service": "postgres",
        "mechanism": "missing_index",
        "explanation": "sequential scan on orders",
    },
    "confidence": 0.9,
    "remediation": {
        "action_type": "create_index",
        "target": "orders_customer_id_idx",
        "params": {},
        "rationale": "index the filtered column",
        "evidence_refs": ["E1"],
    },
    "unknowns": [],
    "postmortem_md": "# Postmortem\n\nMissing index on orders.customer_id.",
}


def metrics_tool(log: list[str] | None = None) -> Tool:
    def fn(q: str = "") -> ToolResult:
        if log is not None:
            log.append(q)
        return ToolResult(text=f"value for {q}")

    return Tool(name="metrics", description="Read a metric.", input_schema=METRICS_SCHEMA, fn=fn)


def raising_tool() -> Tool:
    def fn(**_: Any) -> ToolResult:
        raise RuntimeError("backend down")

    return Tool(name="flaky", description="Always fails.", input_schema=EMPTY_SCHEMA, fn=fn)


def oversized_tool() -> Tool:
    def fn(**_: Any) -> ToolResult:
        return ToolResult(text="x" * (MAX_TEXT_CHARS + 500))

    return Tool(name="big", description="Huge output.", input_schema=EMPTY_SCHEMA, fn=fn)


def investigator(
    model: Any,
    tools: list[Tool] | None = None,
    budget: Budget | None = None,
    transcript: Transcript | None = None,
) -> Investigator:
    return Investigator(
        model=model,
        tools=tools if tools is not None else [metrics_tool()],
        system_prompt="system",
        budget=budget if budget is not None else Budget(),
        transcript=transcript if transcript is not None else Transcript(None),
    )


def tool_result_blocks(msg: dict[str, Any]) -> list[dict[str, Any]]:
    assert msg["role"] == "user"
    assert isinstance(msg["content"], list)
    return msg["content"]


# ---- core loop -----------------------------------------------------------------


def test_happy_path_tool_then_report() -> None:
    model = ScriptedModel(
        [
            response(text("checking metrics"), tool_call("x"), u=usage(100, 20)),
            response(submit(), u=usage(50, 30, cache_read=1000, cache_creation=200)),
        ]
    )
    state = run(investigator(model), "inc-1", "p99 alert on gateway")

    assert state["status"] == "complete"
    assert state["report"] is not None
    assert state["report"]["root_cause"]["mechanism"] == "missing_index"
    assert state["report"]["root_cause"]["service"] == "postgres"
    assert state["usage"]["llm_calls"] == 2
    assert state["usage"]["tool_calls"] == 1
    assert state["usage"]["input_tokens"] == 150
    assert state["usage"]["output_tokens"] == 50
    assert state["usage"]["cache_read_input_tokens"] == 1000
    assert state["usage"]["cache_creation_input_tokens"] == 200
    # Context size of the second call: 50 + 1000 + 200.
    assert state["usage"]["peak_input_tokens"] == 1250
    assert state["evidence"]["E1"]["tool"] == "metrics"
    assert state["evidence"]["E1"]["ok"] is True
    assert state["report_attempts"] == 1


def test_usage_tracks_cost_and_provider_per_call() -> None:
    first = response(tool_call("x"))
    first.update(model="glm", provider="Relace")
    first["usage"]["cost_usd"] = 0.01
    second = response(submit())
    second.update(model="glm", provider="Morph")
    second["usage"]["cost_usd"] = 0.02
    state = run(investigator(ScriptedModel([first, second])), "usage", "alert")
    assert state["usage"]["cost_usd"] == pytest.approx(0.03)
    assert state["usage"]["model_calls"] == [
        {"model": "glm", "provider": "Relace", "cost_usd": 0.01},
        {"model": "glm", "provider": "Morph", "cost_usd": 0.02},
    ]


def test_missing_cost_makes_total_unknown() -> None:
    first = response(tool_call("x"))  # no provider-reported cost
    second = response(submit())
    second["usage"]["cost_usd"] = 0.02
    state = run(investigator(ScriptedModel([first, second])), "unknown-cost", "alert")
    assert state["usage"]["cost_usd"] is None
    assert [call["cost_usd"] for call in state["usage"]["model_calls"]] == [None, 0.02]


def test_tool_result_message_carries_evidence_id() -> None:
    model = ScriptedModel([response(tool_call("x", tid="tu1")), response(submit())])
    state = run(investigator(model), "inc-2", "alert")

    result_msg = state["messages"][2]
    blocks = tool_result_blocks(result_msg)
    assert len(blocks) == 1
    assert blocks[0]["type"] == "tool_result"
    assert blocks[0]["tool_use_id"] == "tu1"
    assert blocks[0]["content"].startswith("[E1] ")
    assert blocks[0]["content"] == "[E1] value for x"
    assert blocks[0]["is_error"] is False
    # The second model call saw that same tool_result.
    assert model.seen[1][2] == result_msg


def test_parallel_tool_calls_share_one_user_message() -> None:
    log: list[str] = []
    model = ScriptedModel(
        [
            response(tool_call("a", tid="tu1"), tool_call("b", tid="tu2")),
            response(submit()),
        ]
    )
    state = run(investigator(model, [metrics_tool(log)]), "inc-3", "alert")

    assert state["status"] == "complete"
    assert log == ["a", "b"]
    assert len(state["messages"]) == 5  # user, assistant, user(results), assistant, user(results)
    blocks = tool_result_blocks(state["messages"][2])
    assert [b["tool_use_id"] for b in blocks] == ["tu1", "tu2"]
    assert [b["content"] for b in blocks] == ["[E1] value for a", "[E2] value for b"]


def test_report_citing_unknown_evidence_is_rejected_then_corrected() -> None:
    bad = {
        **VALID_REPORT,
        "remediation": {**VALID_REPORT["remediation"], "evidence_refs": ["E9"]},
    }
    model = ScriptedModel(
        [
            response(tool_call("x")),
            response(submit(bad, tid="rep1")),
            response(submit(VALID_REPORT, tid="rep2")),
        ]
    )
    state = run(investigator(model), "inc-4", "alert")

    rejected = tool_result_blocks(state["messages"][4])[0]
    assert rejected["tool_use_id"] == "rep1"
    assert rejected["is_error"] is True
    assert "E9" in rejected["content"]

    assert state["status"] == "complete"
    assert state["report_attempts"] == 2
    assert state["report"]["remediation"]["evidence_refs"] == ["E1"]


def test_schema_invalid_report_is_rejected_naming_fields() -> None:
    bad = {
        **VALID_REPORT,
        "confidence": 1.7,
        "root_cause": {**VALID_REPORT["root_cause"], "mechanism": "not_a_mechanism"},
    }
    model = ScriptedModel(
        [
            response(tool_call("x")),
            response(submit(bad, tid="rep1")),
            response(submit(VALID_REPORT, tid="rep2")),
        ]
    )
    state = run(investigator(model), "inc-5", "alert")

    rejected = tool_result_blocks(state["messages"][4])[0]
    assert rejected["is_error"] is True
    assert "confidence" in rejected["content"]
    assert "mechanism" in rejected["content"]
    assert state["status"] == "complete"
    assert state["report_attempts"] == 2


def test_three_invalid_reports_in_a_row_fail() -> None:
    bad = {**VALID_REPORT, "confidence": 2.0}
    model = ScriptedModel(
        [
            response(submit(bad, tid="rep1")),
            response(submit(bad, tid="rep2")),
            response(submit(bad, tid="rep3")),
        ]
    )
    state = run(investigator(model), "inc-6", "alert")

    assert state["status"] == "failed"
    assert state["report"] is None
    assert state["report_attempts"] == 3
    assert model.calls == 3


# ---- budget --------------------------------------------------------------------


def test_oversized_request_is_rejected_before_journal_or_model(tmp_path: Path) -> None:
    import sqlite3

    model = ScriptedModel([])
    cp = tmp_path / "cap.sqlite"
    state = run(
        investigator(model, budget=Budget(max_request_bytes=1)), "oversized", "alert", checkpoint_path=cp
    )
    assert state["status"] == "budget_exhausted"
    assert model.calls == 0
    with sqlite3.connect(str(cp) + ".requests.sqlite") as db:
        assert db.execute("SELECT count(*) FROM requests").fetchone()[0] == 0


def test_cost_reservation_refuses_unbounded_or_unaffordable_request() -> None:
    with pytest.raises(ValueError, match="per-request"):
        Budget(max_cost_usd=1)
    model = ScriptedModel([response(submit())])
    state = run(
        investigator(model, budget=Budget(max_cost_usd=0.1, max_request_cost_usd=0.2)), "cost", "alert"
    )
    assert state["status"] == "budget_exhausted"
    assert model.calls == 0


def test_budget_forces_final_submit_with_budget_note() -> None:
    model = ScriptedModel(
        [
            response(tool_call("a", tid="tu1")),
            response(submit()),  # the forced call
        ]
    )
    state = run(investigator(model, budget=Budget(max_llm_calls=2)), "inc-7", "alert")

    assert state["status"] == "budget_exhausted"
    assert state["report"] is not None
    assert state["report"]["root_cause"]["mechanism"] == "missing_index"
    assert model.calls == 2

    # ScriptedModel keeps a reference to the list it was given, and the graph appends the
    # forced assistant reply to that same list afterwards, so search for the note instead
    # of assuming it is the last message.
    forced_messages = model.seen[1]
    notes = [
        b["text"]
        for m in forced_messages
        if m["role"] == "user" and isinstance(m["content"], list)
        for b in m["content"]
        if b.get("type") == "text" and b["text"].startswith("Budget exhausted")
    ]
    assert len(notes) == 1
    assert "submit_report" in notes[0]


def test_budget_forced_call_without_submit_leaves_report_empty() -> None:
    model = ScriptedModel(
        [
            response(tool_call("a", tid="tu1")),
            response(text("I cannot tell yet.")),
        ]
    )
    state = run(investigator(model, budget=Budget(max_llm_calls=2)), "inc-8", "alert")

    assert state["status"] == "budget_exhausted"
    assert state["report"] is None
    assert model.calls == 2


def test_text_only_reply_gets_nudge_and_loop_continues() -> None:
    model = ScriptedModel(
        [
            response(text("Let me think.")),
            response(tool_call("x")),
            response(submit()),
        ]
    )
    state = run(investigator(model), "inc-9", "alert")

    assert state["status"] == "complete"
    assert model.calls == 3
    assert state["messages"][1]["role"] == "assistant"
    assert state["messages"][2] == {
        "role": "user",
        "content": "Continue the investigation with tools, or call submit_report if you are done.",
    }
    assert state["usage"]["tool_calls"] == 1
    assert state["usage"]["llm_calls"] == 3


def test_raising_tool_and_unknown_tool_return_errors_to_model() -> None:
    model = ScriptedModel(
        [
            response(tool_call("", tid="tu1", name="flaky")),
            response({"type": "tool_use", "id": "tu2", "name": "nosuch", "input": {}}),
            response(submit()),
        ]
    )
    state = run(investigator(model, [raising_tool()]), "inc-10", "alert")

    assert state["status"] == "complete"
    raised = tool_result_blocks(state["messages"][2])[0]
    assert raised["is_error"] is True
    assert raised["content"] == "[E1] flaky failed: RuntimeError: backend down"

    unknown = tool_result_blocks(state["messages"][4])[0]
    assert unknown["is_error"] is True
    assert unknown["content"] == "[E2] unknown tool nosuch"
    assert state["evidence"]["E2"]["ok"] is False


def test_oversized_tool_output_is_truncated_and_marked() -> None:
    model = ScriptedModel([response(tool_call("", tid="tu1", name="big")), response(submit())])
    inv = investigator(model, [oversized_tool()])
    state = run(inv, "inc-11", "alert")

    block = tool_result_blocks(state["messages"][2])[0]
    body = block["content"].removeprefix("[E1] ")
    assert len(body) <= MAX_TEXT_CHARS
    assert body.endswith("[truncated by tool budget]")
    assert state["status"] == "complete"


# ---- transcript and replay -----------------------------------------------------


def test_transcript_records_events_and_replays_to_same_report(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    model = ScriptedModel([response(tool_call("x")), response(submit())])
    first = run(investigator(model, transcript=Transcript(path)), "inc-12", "alert")

    kinds = {json.loads(line)["kind"] for line in path.read_text().splitlines()}
    assert {"llm", "tool", "report_attempt", "finish"} <= kinds

    replay = ScriptedModel.from_transcript(path)
    assert replay.calls == 0
    assert len(replay.responses) == 2
    second = run(investigator(replay), "inc-12", "alert")

    assert replay.calls == 2
    assert second["status"] == first["status"] == "complete"
    assert second["report"] == first["report"]


def test_real_morph_transcript_replays_budget_exhaustion() -> None:
    fixtures = Path(__file__).parent / "fixtures"
    path = fixtures / "morph-flag.jsonl"
    expected = json.loads((fixtures / "morph-flag-expected.json").read_text())
    events = [json.loads(line) for line in path.read_text().splitlines()]
    recorded_tools = [event for event in events if event["kind"] == "tool"]
    seen: list[tuple[str, dict[str, Any]]] = []

    def recorded_tool(name: str) -> Tool:
        def invoke(**kwargs: Any) -> ToolResult:
            seen.append((name, kwargs))
            event = recorded_tools[len(seen) - 1]
            return ToolResult(text=event["text"], ok=event["ok"], raw=event.get("raw"))

        return Tool(name=name, description="Recorded result", input_schema=EMPTY_SCHEMA, fn=invoke)

    tools = [recorded_tool(name) for name in sorted({event["name"] for event in recorded_tools})]
    model = ScriptedModel.from_transcript(path)
    # Historical recording used 30 investigative calls plus one forced call.
    state = run(investigator(model, tools, Budget(max_llm_calls=31)), "morph-replay", "replay")

    assert model.calls == len(model.responses)
    assert seen == [(event["name"], event["input"]) for event in recorded_tools]
    assert state["status"] == expected["status"] == "budget_exhausted"
    assert state["report"] == expected["report"]


# ---- checkpointing -------------------------------------------------------------


class CrashOnSecondCall(ScriptedModel):
    """Serves its first response, then simulates a process crash on the next call."""

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        super().__init__(responses)
        self.attempts = 0

    def create(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        self.attempts += 1
        if self.attempts == 2:
            raise RuntimeError("simulated crash")
        return super().create(system, messages, tools)


def test_checkpoint_resume_does_not_repeat_llm_or_tool_calls(tmp_path: Path) -> None:
    cp = tmp_path / "cp.sqlite"
    log: list[str] = []
    crashing = CrashOnSecondCall([response(tool_call("x")), response(submit())])

    with pytest.raises(RuntimeError, match="simulated crash"):
        run(investigator(crashing, [metrics_tool(log)]), "inc-13", "alert", checkpoint_path=cp)
    assert log == ["x"]

    fresh = ScriptedModel([response(submit())])
    state = run(investigator(fresh, [metrics_tool(log)]), "inc-13", "alert", checkpoint_path=cp)

    assert state["status"] == "failed"
    assert state["report"] is None
    assert fresh.calls == 0  # The interrupted request may have reached the provider.
    assert log == ["x"]  # the tool ran exactly once overall
    assert state["evidence"]["E1"]["tool"] == "metrics"
    assert state["usage"]["tool_calls"] == 1
    assert state["usage"]["llm_calls"] == 1  # Only confirmed responses are counted.


def test_request_journal_replays_completed_and_rejects_changed_request(tmp_path: Path) -> None:
    cp = tmp_path / "journal.sqlite"
    state = initial_state("journal", "alert")
    first = ScriptedModel([response(text("saved"))])
    recorded, used = run_single(investigator(first), state, state["messages"], cp)
    replay = ScriptedModel([])
    cached, replayed_usage = run_single(investigator(replay), state, state["messages"], cp)
    assert cached == recorded and replayed_usage == used
    assert replay.calls == 0
    with pytest.raises(RequestInterrupted, match="changed"):
        run_single(investigator(replay), state, [{"role": "user", "content": "different"}], cp)


def test_deadline_interrupts_model_and_blocks_retry(tmp_path: Path) -> None:
    import signal

    entered = False

    class SlowModel(ScriptedModel):
        def create(
            self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
        ) -> dict[str, Any]:
            nonlocal entered
            entered = True
            signal.raise_signal(signal.SIGALRM)
            raise AssertionError("deadline signal did not interrupt request")

    cp = tmp_path / "deadline.sqlite"
    state = run(investigator(SlowModel([])), "deadline", "alert", checkpoint_path=cp, deadline_s=30)
    assert state["status"] == "deadline_exceeded"
    assert entered
    fresh = ScriptedModel([])
    again = run(investigator(fresh), "deadline", "alert", checkpoint_path=cp)
    assert again["status"] == "failed" and fresh.calls == 0


def test_single_request_deadline_propagates(tmp_path: Path) -> None:
    import signal

    from pageragent.graph import InvestigationInterrupted

    class SlowModel(ScriptedModel):
        def create(
            self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
        ) -> dict[str, Any]:
            signal.raise_signal(signal.SIGALRM)
            raise AssertionError("deadline signal did not interrupt request")

    state = initial_state("single-deadline", "alert")
    with pytest.raises(InvestigationInterrupted) as caught:
        run_single(investigator(SlowModel([])), state, state["messages"], tmp_path / "cp", deadline_s=30)
    assert caught.value.status == "deadline_exceeded"
    with pytest.raises(RequestInterrupted, match="outcome unknown"):
        run_single(investigator(ScriptedModel([])), state, state["messages"], tmp_path / "cp")


def test_nested_deadline_includes_time_spent_collecting_evidence() -> None:
    import time

    from pageragent.graph import InvestigationInterrupted, deadline_scope

    start = time.monotonic()
    with pytest.raises(InvestigationInterrupted) as caught, deadline_scope(0.3):
        time.sleep(0.18)  # Evidence collection precedes the model request.
        with deadline_scope(0.3):
            time.sleep(1)
    assert caught.value.status == "deadline_exceeded"
    assert time.monotonic() - start < 0.43


def test_nested_deadline_restores_remaining_outer_time() -> None:
    import signal
    import time

    from pageragent.graph import deadline_scope

    with deadline_scope(0.5):
        with deadline_scope(0.4):
            time.sleep(0.1)
        remaining, _ = signal.getitimer(signal.ITIMER_REAL)
        assert 0 < remaining < 0.46


def test_cancelled_request_records_terminal_status(tmp_path: Path) -> None:
    import os
    import signal

    class CancelledModel(ScriptedModel):
        def create(
            self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
        ) -> dict[str, Any]:
            os.kill(os.getpid(), signal.SIGTERM)
            raise AssertionError("signal did not interrupt the request")

    previous = signal.getsignal(signal.SIGTERM)
    state = run(investigator(CancelledModel([])), "cancel", "alert", checkpoint_path=tmp_path / "cp")
    assert state["status"] == "cancelled"
    assert state["usage"]["cost_usd"] is None
    assert signal.getsignal(signal.SIGTERM) == previous


def test_rerun_of_finished_incident_returns_state_without_model_call(tmp_path: Path) -> None:
    cp = tmp_path / "cp.sqlite"
    first = run(
        investigator(ScriptedModel([response(tool_call("x")), response(submit())])),
        "inc-14",
        "alert",
        checkpoint_path=cp,
    )
    assert first["status"] == "complete"

    idle = ScriptedModel([])
    again = run(investigator(idle), "inc-14", "alert", checkpoint_path=cp)

    assert idle.calls == 0
    assert again["status"] == "complete"
    assert again["report"] == first["report"]

    with pytest.raises(ValueError, match="identity"):
        run(investigator(idle), "inc-14", "changed alert", checkpoint_path=cp)
    with pytest.raises(ValueError, match="identity"):
        run(investigator(ScriptedModel([], name="other")), "inc-14", "alert", checkpoint_path=cp)
    assert idle.calls == 0


def test_investigate_resumes_original_context_and_rejects_changed_alerts(tmp_path: Path) -> None:
    from pageragent.__main__ import investigate

    out, cp = tmp_path / "out", tmp_path / "cp.sqlite"
    first = ScriptedModel([response(text("no report"))])
    budget = Budget(max_llm_calls=1)
    state = investigate([], out, "cli-resume", first, budget=budget, checkpoint=cp)
    assert state["status"] == "budget_exhausted"
    saved = json.loads((out / "context.json").read_text())
    again = ScriptedModel([])
    resumed = investigate([], out, "cli-resume", again, budget=budget, checkpoint=cp)
    assert resumed["status"] == "budget_exhausted" and again.calls == 0
    assert json.loads((out / "context.json").read_text()) == saved
    with pytest.raises(ValueError, match="context differs"):
        investigate(
            [{"labels": {"alertname": "changed"}}], out, "cli-resume", again, budget=budget, checkpoint=cp
        )


# ---- construction --------------------------------------------------------------


def test_investigator_rejects_reserved_report_tool_name() -> None:
    reserved = Tool(
        name=REPORT_TOOL,
        description="Imposter.",
        input_schema=EMPTY_SCHEMA,
        fn=lambda: ToolResult(text="nope"),
    )
    with pytest.raises(ValueError, match="reserved"):
        Investigator(model=ScriptedModel([]), tools=[reserved], system_prompt="system")


def test_finalization_reserve_routes_at_boundary(monkeypatch: Any) -> None:
    from pageragent import graph

    clock = [0.0]
    monkeypatch.setattr(graph.time, "monotonic", lambda: clock[0])

    class TimedModel(ScriptedModel):
        def create(self, system: str, messages: Any, tools: Any) -> dict[str, Any]:
            result = super().create(system, messages, tools)
            clock[0] = 60.0
            return result

    model = TimedModel([response(tool_call("q")), response(submit())])
    state = run(
        investigator(model, [metrics_tool()], Budget(reserve_final_seconds=60)),
        "reserve",
        "alert",
        deadline_s=120,
    )
    assert state["status"] == "budget_exhausted"
    assert state["report"] is not None
    assert len(model.seen) == 2
    assert "Budget exhausted" in str(model.seen[1])


def test_zero_reserve_preserves_normal_calls(monkeypatch: Any) -> None:
    from pageragent import graph

    monkeypatch.setattr(graph.time, "monotonic", lambda: 100.0)
    model = ScriptedModel([response(tool_call("q")), response(submit())])
    state = run(investigator(model, [metrics_tool()]), "no-reserve", "alert", deadline_s=120)
    assert state["status"] == "complete"
    assert "Budget exhausted" not in str(model.seen[1])


def test_finalization_reserve_cannot_bypass_cost_limit() -> None:
    model = ScriptedModel([response(submit())])
    inv = investigator(
        model, budget=Budget(max_cost_usd=0.1, max_request_cost_usd=0.2, reserve_final_seconds=60)
    )
    inv.finalization_at = 0
    state = initial_state("limited", "alert")
    assert inv.node_llm(state)["status"] == "budget_exhausted"
    assert inv.node_force(state)["status"] == "budget_exhausted"
    assert not model.seen


@pytest.mark.parametrize("value", [True, -1, float("nan"), float("inf")])
def test_finalization_reserve_rejects_invalid_values(value: float) -> None:
    with pytest.raises(ValueError, match="finalization reserve"):
        Budget(reserve_final_seconds=value)


@pytest.mark.parametrize("deadline", [None, 60, 59])
def test_finalization_reserve_requires_longer_deadline(deadline: float | None) -> None:
    inv = investigator(ScriptedModel([]), budget=Budget(reserve_final_seconds=60))
    with pytest.raises(ValueError, match="longer finite deadline"):
        run(inv, "invalid-reserve", "alert", deadline_s=deadline)
