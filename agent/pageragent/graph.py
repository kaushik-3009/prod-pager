"""The investigation loop as a checkpointed LangGraph (ADR-0007).

    llm ──tool_use──▶ tools ──▶ llm ... ──submit_report(valid)──▶ finish
     │                                    budget hit ──▶ force ──▶ finish
     └─no tool call──▶ nudge ──▶ llm

LLM calls and tool calls are separate nodes, so a crash after a tool call
resumes without re-running it. Node outputs are JSON, so they checkpoint in
SQLite. Each tool result is numbered as evidence (E1, E2, ...); a report is
accepted only if every id it cites exists (DESIGN I2).

Billing: one `Investigator.call` is one provider request. Budgets are checked
before it, it is journaled so a resume never pays twice, and nothing retries
it: a request whose outcome is unknown ends the run as failed.
"""

from __future__ import annotations

import hashlib
import json
import math
import signal
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from .llm import ModelClient
from .schema import report_tool_schema, validate_report
from .tools.base import Tool
from .transcript import Transcript

REPORT_TOOL = "submit_report"
MAX_REPORT_ATTEMPTS = 3
TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
CONTEXT_KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


@dataclass(frozen=True)
class Budget:
    """Per-investigation limits, all checked before each model request."""

    max_llm_calls: int = 30
    max_input_tokens: int = 1_500_000  # summed over calls, cached reads included
    max_output_tokens: int = 120_000
    max_request_bytes: int = 65_536  # serialized request envelope
    max_cost_usd: float | None = None
    max_request_cost_usd: float | None = None  # assumed upper bound per request, reserved up front

    def __post_init__(self) -> None:
        if self.max_llm_calls < 1:
            raise ValueError("max_llm_calls must be positive")
        if self.max_request_bytes < 1:
            raise ValueError("max_request_bytes must be positive")
        if (self.max_cost_usd is None) != (self.max_request_cost_usd is None):
            raise ValueError("cost cap requires a per-request upper bound")
        for value in (self.max_cost_usd, self.max_request_cost_usd):
            if value is not None and (not math.isfinite(value) or value <= 0):
                raise ValueError("cost limits must be positive and finite")


class ModelCall(TypedDict):
    model: str | None
    provider: str | None
    cost_usd: float | None


class Usage(TypedDict):
    llm_calls: int
    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int
    cache_creation_input_tokens: int
    peak_input_tokens: int
    tool_calls: int
    cost_usd: float | None  # None once any call's cost is unknown
    model_calls: list[ModelCall]


Status = Literal["running", "complete", "budget_exhausted", "failed", "cancelled", "deadline_exceeded"]


class State(TypedDict):
    incident_id: str
    messages: list[dict[str, Any]]
    evidence: dict[str, dict[str, Any]]
    usage: Usage
    report: dict[str, Any] | None
    status: Status
    report_attempts: int
    started_at: float
    finished_at: float | None


def initial_state(incident_id: str, first_message: str) -> State:
    return State(
        incident_id=incident_id,
        messages=[{"role": "user", "content": first_message}],
        evidence={},
        usage=Usage(
            llm_calls=0,
            input_tokens=0,
            output_tokens=0,
            cache_read_input_tokens=0,
            cache_creation_input_tokens=0,
            peak_input_tokens=0,
            tool_calls=0,
            cost_usd=None,
            model_calls=[],
        ),
        report=None,
        status="running",
        report_attempts=0,
        started_at=time.time(),
        finished_at=None,
    )


class RequestInterrupted(RuntimeError):
    """A journaled request may have been billed, or differs from the one saved for its slot."""


class BudgetExceeded(RequestInterrupted):
    """A request was refused before it was sent."""


class IdentityMismatch(ValueError):
    """A checkpoint belongs to a different run configuration."""


class InvestigationInterrupted(BaseException):
    def __init__(self, status: Literal["deadline_exceeded", "cancelled"]) -> None:
        self.status = status
        super().__init__(status)


def model_config(model: ModelClient) -> dict[str, Any]:
    return {key: getattr(model, key, None) for key in ("name", "effort", "max_tokens", "providers")}


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class Checkpoint:
    """Durable state of a run: LangGraph checkpoints in `path`, and in `path.requests.sqlite`
    the run's identity and saved context plus a journal of model requests by ordinal."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.db = sqlite3.connect(f"{path}.requests.sqlite")
        with self.db:
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS requests (incident TEXT, ordinal INTEGER, "
                "hash TEXT, response TEXT, PRIMARY KEY (incident, ordinal))"
            )
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS runs (incident TEXT PRIMARY KEY, identity TEXT, context TEXT)"
            )

    def __enter__(self) -> Checkpoint:
        return self

    def __exit__(self, *exc: object) -> None:
        self.db.close()

    def load_run(self, incident: str, identity: str) -> dict[str, Any] | None:
        """The saved context of this run, or None if the checkpoint has not seen it."""
        row = self.db.execute("SELECT identity, context FROM runs WHERE incident=?", (incident,)).fetchone()
        if row is None:
            return None
        if row[0] != identity:
            raise IdentityMismatch("checkpoint run identity differs from this investigation")
        context: dict[str, Any] = json.loads(row[1])
        return context

    def save_run(self, incident: str, identity: str, context: dict[str, Any]) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO runs VALUES (?, ?, ?)", (incident, identity, json.dumps(context))
            )

    def reserve(self, incident: str, ordinal: int, request_hash: str) -> dict[str, Any] | None:
        """Claim a request slot. Returns the saved response if that request already completed."""
        with self.db:
            inserted = self.db.execute(
                "INSERT OR IGNORE INTO requests VALUES (?, ?, ?, NULL)", (incident, ordinal, request_hash)
            ).rowcount
            saved_hash, response = self.db.execute(
                "SELECT hash, response FROM requests WHERE incident=? AND ordinal=?", (incident, ordinal)
            ).fetchone()
        if saved_hash != request_hash:
            raise RequestInterrupted("request changed for reserved ordinal")
        if response is None and not inserted:
            raise RequestInterrupted("request outcome unknown; refusing automatic retry")
        return json.loads(response) if response is not None else None

    def complete(self, incident: str, ordinal: int, response: dict[str, Any]) -> None:
        with self.db:
            self.db.execute(
                "UPDATE requests SET response=? WHERE incident=? AND ordinal=?",
                (json.dumps(response), incident, ordinal),
            )

    @contextmanager
    def saver(self) -> Iterator[Any]:
        from langgraph.checkpoint.sqlite import SqliteSaver

        conn = sqlite3.connect(str(self.path), check_same_thread=False)
        try:
            yield SqliteSaver(conn)
        finally:
            conn.close()


@contextmanager
def deadline_scope(deadline_s: float | None) -> Iterator[None]:
    """Raise InvestigationInterrupted on the deadline (SIGALRM), SIGINT or SIGTERM."""
    if deadline_s is not None and (not math.isfinite(deadline_s) or deadline_s <= 0):
        raise ValueError("deadline must be positive and finite")
    if threading.current_thread() is not threading.main_thread():
        if deadline_s is not None:
            raise RuntimeError("hard deadline requires the main thread")
        yield
        return
    if signal.getitimer(signal.ITIMER_REAL)[0] > 0:
        raise RuntimeError("deadline scopes do not nest")

    def interrupt(signum: int, frame: Any) -> None:
        raise InvestigationInterrupted("deadline_exceeded" if signum == signal.SIGALRM else "cancelled")

    old = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGALRM)}
    try:
        for sig in old:
            signal.signal(sig, interrupt)
        if deadline_s is not None:
            signal.setitimer(signal.ITIMER_REAL, deadline_s)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        for sig, handler in old.items():
            signal.signal(sig, handler)


def _cost(value: Any) -> float | None:
    try:
        cost = float(value)
    except (TypeError, ValueError):
        return None
    return cost if math.isfinite(cost) and cost >= 0 else None


def _add_usage(usage: Usage, resp: dict[str, Any]) -> Usage:
    ru = resp.get("usage") or {}
    cost = _cost(ru.get("cost_usd"))
    u = Usage(**usage)
    total = u["cost_usd"] if u["llm_calls"] else 0.0
    u["cost_usd"] = None if total is None or cost is None else total + cost
    call = ModelCall(model=resp.get("model"), provider=resp.get("provider"), cost_usd=cost)
    u["model_calls"] = [*u["model_calls"], call]
    u["llm_calls"] += 1
    for k in TOKEN_KEYS:
        u[k] += int(ru.get(k) or 0)  # type: ignore[literal-required]
    u["peak_input_tokens"] = max(u["peak_input_tokens"], sum(int(ru.get(k) or 0) for k in CONTEXT_KEYS))
    return u


def _tool_result(tid: str, content: str, is_error: bool | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "tool_result", "tool_use_id": tid}
    if is_error is not None:
        out["is_error"] = is_error
    out["content"] = content
    return out


class Investigator:
    """Runs one investigation against a model with the given tools. Does not modify the model."""

    def __init__(
        self,
        model: ModelClient,
        tools: list[Tool],
        system_prompt: str,
        budget: Budget | None = None,
        transcript: Transcript | None = None,
        checkpoint: Checkpoint | None = None,
    ) -> None:
        self.model, self.system_prompt = model, system_prompt
        self.budget = budget or Budget()
        self.transcript = transcript or Transcript(None)
        self.checkpoint = checkpoint
        self.by_name = {t.name: t for t in tools}
        if REPORT_TOOL in self.by_name:
            raise ValueError(f"{REPORT_TOOL} is reserved")
        self.tool_defs: list[dict[str, Any]] = [
            {"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools
        ] + [
            {
                "name": REPORT_TOOL,
                "description": "Submit the final incident report. Call this exactly once, when the root "
                "cause is supported by evidence ids from earlier tool results (E1, E2, ...). "
                "If evidence is weak, still submit, with lower confidence and the gaps in `unknowns`.",
                "input_schema": report_tool_schema(),
            }
        ]
        self.in_flight = False  # a request was sent and may be billed, but has not returned

    # ---- model requests -------------------------------------------------------------

    def over_budget(self, u: Usage) -> str | None:
        b = self.budget
        if u["llm_calls"] >= b.max_llm_calls:
            return f"llm_calls {u['llm_calls']} >= {b.max_llm_calls}"
        cost_cap, per_request = b.max_cost_usd, b.max_request_cost_usd
        if cost_cap is not None and per_request is not None and (u["llm_calls"] + 1) * per_request > cost_cap:
            return "cost reservation exceeds budget"
        total_in = u["input_tokens"] + u["cache_read_input_tokens"] + u["cache_creation_input_tokens"]
        if total_in >= b.max_input_tokens:
            return f"input_tokens {total_in} >= {b.max_input_tokens}"
        if u["output_tokens"] >= b.max_output_tokens:
            return f"output_tokens {u['output_tokens']} >= {b.max_output_tokens}"
        return None

    def call(self, state: State, messages: list[dict[str, Any]]) -> tuple[dict[str, Any], Usage]:
        """Make one budget-checked, journaled model request; return the response and updated usage."""
        if why := self.over_budget(state["usage"]):
            raise BudgetExceeded(why)
        envelope = json.dumps(
            {"system": self.system_prompt, "messages": messages, "tools": self.tool_defs}, ensure_ascii=True
        ).encode()
        if len(envelope) > self.budget.max_request_bytes:
            raise BudgetExceeded(
                f"request envelope {len(envelope)} bytes exceeds {self.budget.max_request_bytes}"
            )
        incident, ordinal = state["incident_id"], state["usage"]["llm_calls"] + 1
        request_hash = digest([model_config(self.model), self.system_prompt, messages, self.tool_defs])
        resp = self.checkpoint.reserve(incident, ordinal, request_hash) if self.checkpoint else None
        replayed = resp is not None
        if resp is None:
            self.transcript.write("request_attempt", step=ordinal, cost_usd=None)
            self.in_flight = True
            try:
                resp = self.model.create(self.system_prompt, messages, self.tool_defs)
            except BaseException:
                self.transcript.write("request_failed", cost_usd=None)
                raise
            if self.checkpoint:
                self.checkpoint.complete(incident, ordinal, resp)
            self.in_flight = False
        else:
            self.transcript.write("request_replayed", step=ordinal)
        u = _add_usage(state["usage"], resp)
        self.transcript.write(
            "llm",
            step=u["llm_calls"],
            model=resp.get("model", self.model.name),
            stop_reason=resp.get("stop_reason"),
            usage=resp.get("usage") or {},
            response=resp,
            replayed=replayed,
        )
        return resp, u

    def submit(
        self, args: dict[str, Any], evidence: dict[str, Any], attempt: int | str
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Validate a submitted report against the evidence so far and record the attempt."""
        report, err = validate_report(args, set(evidence))
        self.transcript.write("report_attempt", attempt=attempt, ok=report is not None, error=err)
        return report, err

    # ---- nodes ----------------------------------------------------------------------

    def node_llm(self, state: State) -> dict[str, Any]:
        u = state["usage"]
        why = self.over_budget(u)
        if why is None and u["llm_calls"] == self.budget.max_llm_calls - 1:
            why = "last call reserved for final report"
        if why:
            self.transcript.write("budget", reason=why)
            return {"status": "budget_exhausted"}
        resp, u = self.call(state, state["messages"])
        return {
            "messages": [*state["messages"], {"role": "assistant", "content": resp["content"]}],
            "usage": u,
        }

    def node_tools(self, state: State) -> dict[str, Any]:
        evidence = dict(state["evidence"])
        usage = Usage(**state["usage"])
        report, status, attempts = state["report"], state["status"], state["report_attempts"]
        results: list[dict[str, Any]] = []
        for block in state["messages"][-1]["content"]:
            if block.get("type") != "tool_use":
                continue
            name, args, tid = block["name"], block.get("input") or {}, block["id"]
            if name == REPORT_TOOL:
                attempts += 1
                rep, err = self.submit(args, evidence, attempts)
                if rep is None:
                    results.append(_tool_result(tid, f"Report rejected, fix and resubmit: {err}", True))
                else:
                    report, status = rep, ("complete" if status == "running" else status)
                    results.append(_tool_result(tid, "Report accepted."))
                continue
            usage["tool_calls"] += 1
            eid = f"E{len(evidence) + 1}"
            t0 = time.time()
            tool = self.by_name.get(name)
            if tool is None:
                text, ok, raw = f"unknown tool {name}", False, None
            else:
                r = tool(**args) if isinstance(args, dict) else tool()
                text, ok, raw = r.text, r.ok, r.raw
            evidence[eid] = {"tool": name, "input": args, "ok": ok}
            self.transcript.write(
                "tool",
                evidence_id=eid,
                name=name,
                input=args,
                ok=ok,
                latency_s=round(time.time() - t0, 3),
                text=text,
                raw=raw,
            )
            results.append(_tool_result(tid, f"[{eid}] {text}", not ok))
        if report is None and attempts >= MAX_REPORT_ATTEMPTS:
            status = "failed"
        return {
            "messages": [*state["messages"], {"role": "user", "content": results}],
            "evidence": evidence,
            "usage": usage,
            "report": report,
            "status": status,
            "report_attempts": attempts,
        }

    @staticmethod
    def node_nudge(state: State) -> dict[str, Any]:
        text = "Continue the investigation with tools, or call submit_report if you are done."
        return {"messages": [*state["messages"], {"role": "user", "content": text}]}

    def node_force(self, state: State) -> dict[str, Any]:
        """Spend the reserved final call on a report, if every limit still allows it."""
        if why := self.over_budget(state["usage"]):
            self.transcript.write("budget", reason=why)
            return {"status": "budget_exhausted"}
        msgs = list(state["messages"])
        note = (
            "Budget exhausted. Call submit_report now with your best current hypothesis, "
            "confidence reflecting the uncertainty. Do not call any other tool."
        )
        if msgs and msgs[-1]["role"] == "user":
            content = msgs[-1]["content"]
            content = content if isinstance(content, list) else [{"type": "text", "text": content}]
            msgs[-1] = {"role": "user", "content": [*content, {"type": "text", "text": note}]}
        else:
            msgs.append({"role": "user", "content": note})
        resp, u = self.call(state, msgs)
        msgs.append({"role": "assistant", "content": resp["content"]})
        out: dict[str, Any] = {"messages": msgs, "usage": u, "status": "budget_exhausted"}
        for block in resp["content"]:
            if block.get("type") == "tool_use" and block["name"] == REPORT_TOOL:
                rep, _ = self.submit(block.get("input") or {}, state["evidence"], "forced")
                if rep is not None:
                    out["report"] = rep
                break
        return out

    def node_finish(self, state: State) -> dict[str, Any]:
        self.transcript.write("finish", status=state["status"], usage=state["usage"])
        return {"finished_at": time.time()}

    @staticmethod
    def after_llm(state: State) -> str:
        if state["status"] == "budget_exhausted":
            return "force"
        last = state["messages"][-1]["content"]
        return "tools" if any(b.get("type") == "tool_use" for b in last) else "nudge"

    @staticmethod
    def after_tools(state: State) -> str:
        return "finish" if state["status"] in ("complete", "failed") else "llm"

    def graph(self, checkpointer: Any = None) -> Any:
        g = StateGraph(State)
        for name in ("llm", "tools", "nudge", "force", "finish"):
            g.add_node(name, getattr(self, f"node_{name}"))
        g.add_edge(START, "llm")
        g.add_conditional_edges("llm", self.after_llm, ["tools", "nudge", "force"])
        g.add_conditional_edges("tools", self.after_tools, ["llm", "finish"])
        g.add_edge("nudge", "llm")
        g.add_edge("force", "finish")
        g.add_edge("finish", END)
        return g.compile(checkpointer=checkpointer)

    # ---- running --------------------------------------------------------------------

    def run(self, state: State) -> State:
        """Run the tool loop to the end, or resume it from the checkpoint. Updates `state` in place."""
        cfg = {
            "configurable": {"thread_id": state["incident_id"]},
            "recursion_limit": 4 * self.budget.max_llm_calls + 20,
        }
        if self.checkpoint is None:
            for values in self.graph().stream(dict(state), cfg, stream_mode="values"):
                state.update(values)
            return state
        with self.checkpoint.saver() as saver:
            graph = self.graph(saver)
            snap = graph.get_state(cfg)
            if snap.values:
                state.update(snap.values)
                if not snap.next:  # already finished
                    return state
            for values in graph.stream(None if snap.values else dict(state), cfg, stream_mode="values"):
                state.update(values)
        return state

    @contextmanager
    def guard(self, state: State, deadline_s: float | None) -> Iterator[None]:
        """Apply the deadline, and turn an interruption into a terminal status on `state`."""
        try:
            with deadline_scope(deadline_s):
                yield
        except (InvestigationInterrupted, RequestInterrupted) as exc:
            if isinstance(exc, InvestigationInterrupted):
                state["status"] = exc.status
            else:
                state["status"] = "budget_exhausted" if isinstance(exc, BudgetExceeded) else "failed"
            if self.in_flight or state["status"] == "failed":
                state["usage"]["cost_usd"] = None  # a request may have been billed
            self.in_flight = False
            state["finished_at"] = time.time()
            self.transcript.write("finish", status=state["status"], reason=str(exc), usage=state["usage"])
