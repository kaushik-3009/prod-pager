"""The investigation loop as a checkpointed LangGraph (ADR-0007).

    llm ──tool_use──▶ tools ──▶ llm ... ──submit_report(valid)──▶ END
     │                                    budget hit ──▶ force ──▶ END
     └─no tool call──▶ nudge ──▶ llm

LLM calls and tool calls are separate nodes, so a crash after a tool call
resumes without re-paying for the LLM call that asked for it. Every node's
output is JSON (no SDK objects), so it checkpoints in SQLite.

Each read-only tool result is numbered as evidence (E1, E2, ...). A report is
accepted only if every evidence id it cites exists (DESIGN I2).
"""

from __future__ import annotations

import hashlib
import json
import math
import signal
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from .llm import ModelClient
from .schema import IncidentReport, report_tool_schema
from .tools.base import Tool

REPORT_TOOL = "submit_report"


@dataclass(frozen=True)
class Budget:
    """Call cap and observed token thresholds; optional conservative cost reservation."""

    max_llm_calls: int = 30
    max_input_tokens: int = 1_500_000  # summed over calls (cached reads included)
    max_output_tokens: int = 120_000
    max_request_bytes: int = 65_536
    max_cost_usd: float | None = None
    max_request_cost_usd: float | None = None
    reserve_final_seconds: float = 0

    def __post_init__(self) -> None:
        if (
            isinstance(self.reserve_final_seconds, bool)
            or not math.isfinite(self.reserve_final_seconds)
            or self.reserve_final_seconds < 0
        ):
            raise ValueError("finalization reserve must be finite and nonnegative")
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
    cost_usd: float | None
    model_calls: list[ModelCall]


class State(TypedDict):
    incident_id: str
    messages: list[dict[str, Any]]
    evidence: dict[str, dict[str, Any]]
    usage: Usage
    report: dict[str, Any] | None
    status: Literal["running", "complete", "budget_exhausted", "failed", "cancelled", "deadline_exceeded"]
    report_attempts: int
    started_at: float
    finished_at: float | None
    pending_request: bool


def _empty_usage() -> Usage:
    return Usage(
        llm_calls=0,
        input_tokens=0,
        output_tokens=0,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=0,
        peak_input_tokens=0,
        tool_calls=0,
        cost_usd=None,
        model_calls=[],
    )


class Transcript:
    """Append-only JSONL of every LLM call and tool call, with token counts."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, kind: str, **data: Any) -> None:
        if self.path:
            with self.path.open("a") as f:
                f.write(json.dumps({"ts": time.time(), "kind": kind, **data}, default=str) + "\n")


class RequestInterrupted(RuntimeError):
    """An existing request may have been billed or differs from the saved request."""


class BudgetExceeded(RequestInterrupted):
    """A request was rejected before it was sent because its budget is exhausted."""


class IdentityMismatch(ValueError):
    """A checkpoint belongs to another request or predates identity tracking."""


def model_config(model: ModelClient) -> dict[str, Any]:
    return {key: getattr(model, key, None) for key in ("name", "effort", "max_tokens", "providers")}


def run_identity(inv: Investigator, first_message: str) -> str:
    payload = [first_message, model_config(inv.model), inv.system_prompt, inv.tool_defs, vars(inv.budget)]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


class RequestJournal:
    def __init__(self, path: str | Path) -> None:
        self.conn = sqlite3.connect(str(path))
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS requests (incident TEXT, ordinal INTEGER, "
            "hash TEXT, response TEXT, PRIMARY KEY (incident, ordinal))"
        )
        self.conn.execute("CREATE TABLE IF NOT EXISTS run_identity (incident TEXT PRIMARY KEY, hash TEXT)")
        self.conn.commit()

    def check_identity(self, incident: str, digest: str, *, checkpoint_exists: bool) -> None:
        with self.conn:
            row = self.conn.execute("SELECT hash FROM run_identity WHERE incident=?", (incident,)).fetchone()
            if row is None:
                if checkpoint_exists:
                    raise IdentityMismatch("checkpoint has no run identity")
                self.conn.execute("INSERT INTO run_identity VALUES (?, ?)", (incident, digest))
            elif row[0] != digest:
                raise IdentityMismatch("checkpoint run identity differs")

    def reserve(self, incident: str, ordinal: int, digest: str) -> dict[str, Any] | None:
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO requests VALUES (?, ?, ?, NULL)", (incident, ordinal, digest)
            )
            row = self.conn.execute(
                "SELECT hash, response FROM requests WHERE incident=? AND ordinal=?", (incident, ordinal)
            ).fetchone()
            if row[0] != digest:
                raise RequestInterrupted("request changed for reserved ordinal")
            # changes() is one only when this transaction inserted the reservation.
            inserted = self.conn.execute("SELECT changes()").fetchone()[0]
            if not inserted and row[1] is None:
                raise RequestInterrupted("request outcome unknown; refusing automatic retry")
            return json.loads(row[1]) if row[1] is not None else None

    def complete(self, incident: str, ordinal: int, response: dict[str, Any]) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE requests SET response=? WHERE incident=? AND ordinal=?",
                (json.dumps(response), incident, ordinal),
            )


@dataclass
class Investigator:
    model: ModelClient
    tools: list[Tool]
    system_prompt: str
    budget: Budget = field(default_factory=Budget)
    transcript: Transcript = field(default_factory=lambda: Transcript(None))
    max_report_attempts: int = 3
    journal: RequestJournal | None = field(default=None, init=False, repr=False)
    finalization_at: float | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        # Retries are separate billable requests and cannot bypass the graph's cap.
        if hasattr(self.model, "max_attempts"):
            self.model.max_attempts = 1
        self.by_name = {t.name: t for t in self.tools}
        if REPORT_TOOL in self.by_name:
            raise ValueError(f"{REPORT_TOOL} is reserved")
        self.tool_defs: list[dict[str, Any]] = [
            {"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in self.tools
        ] + [
            {
                "name": REPORT_TOOL,
                "description": "Submit the final incident report. Call this exactly once, when the root "
                "cause is supported by evidence ids from earlier tool results (E1, E2, ...). "
                "If evidence is weak, still submit, with lower confidence and the gaps in `unknowns`.",
                "input_schema": report_tool_schema(),
            }
        ]

    # ---- nodes ---------------------------------------------------------------

    def _over_budget(self, u: Usage) -> str | None:
        b = self.budget
        if u["llm_calls"] >= b.max_llm_calls:
            return f"llm_calls {u['llm_calls']} >= {b.max_llm_calls}"
        if (
            b.max_cost_usd is not None
            and b.max_request_cost_usd is not None
            and (u["llm_calls"] + 1) * b.max_request_cost_usd > b.max_cost_usd
        ):
            return "cost reservation exceeds budget"
        total_in = u["input_tokens"] + u["cache_read_input_tokens"] + u["cache_creation_input_tokens"]
        if total_in >= b.max_input_tokens:
            return f"input_tokens {total_in} >= {b.max_input_tokens}"
        if u["output_tokens"] >= b.max_output_tokens:
            return f"output_tokens {u['output_tokens']} >= {b.max_output_tokens}"
        return None

    def _call(self, state: State, messages: list[dict[str, Any]]) -> tuple[dict[str, Any], Usage]:
        # This bounds our serialized envelope, not model-specific tokens or the
        # provider's complete wire representation.
        envelope = json.dumps(
            {"system": self.system_prompt, "messages": messages, "tools": self.tool_defs},
            ensure_ascii=True,
        ).encode()
        if len(envelope) > self.budget.max_request_bytes:
            raise BudgetExceeded(
                f"request envelope {len(envelope)} bytes exceeds {self.budget.max_request_bytes}"
            )
        ordinal = state["usage"]["llm_calls"] + 1
        digest = hashlib.sha256(
            json.dumps(
                [model_config(self.model), self.system_prompt, messages, self.tool_defs], sort_keys=True
            ).encode()
        ).hexdigest()
        resp = self.journal.reserve(state["incident_id"], ordinal, digest) if self.journal else None
        replayed = resp is not None
        if resp is None:
            self.transcript.write("request_attempt", step=ordinal, cost_usd=None)
            try:
                resp = self.model.create(self.system_prompt, messages, self.tool_defs)
                if self.journal:
                    self.journal.complete(state["incident_id"], ordinal, resp)
            except BaseException:
                self.transcript.write("request_failed", cost_usd=None)
                raise
        else:
            self.transcript.write("request_replayed", step=ordinal)
        ru = resp.get("usage") or {}
        u = Usage(**state["usage"])
        # Older checkpoints lack cost/provider tracking; their earlier cost is unknown.
        previous_calls = u["llm_calls"]
        previous_cost = u.get("cost_usd")
        raw_cost = ru.get("cost_usd")
        try:
            cost = float(raw_cost) if raw_cost is not None else None
            if cost is not None and (not math.isfinite(cost) or cost < 0):
                cost = None
        except (TypeError, ValueError):
            cost = None
        u["cost_usd"] = (
            cost
            if previous_calls == 0
            else previous_cost + cost
            if previous_cost is not None and cost is not None
            else None
        )
        u["model_calls"] = [
            *u.get("model_calls", []),
            {"model": resp.get("model"), "provider": resp.get("provider"), "cost_usd": cost},
        ]
        u["llm_calls"] += 1
        for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
            u[k] += int(ru.get(k) or 0)
        ctx = sum(
            int(ru.get(k) or 0)
            for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        )
        u["peak_input_tokens"] = max(u["peak_input_tokens"], ctx)
        self.transcript.write(
            "llm",
            step=u["llm_calls"],
            model=resp.get("model", self.model.name),
            stop_reason=resp.get("stop_reason"),
            usage=ru,
            response=resp,
            replayed=replayed,
        )
        return resp, u

    def node_llm(self, state: State) -> dict[str, Any]:
        why = self._over_budget(state["usage"])
        if why is None and self.finalization_at is not None and time.monotonic() >= self.finalization_at:
            why = "time reserved for final report"
        if why is None and state["usage"]["llm_calls"] == self.budget.max_llm_calls - 1:
            why = "last call reserved for final report"
        if why:
            self.transcript.write("budget", reason=why)
            return {"status": "budget_exhausted", "pending_request": False}
        resp, u = self._call(state, state["messages"])
        return {
            "messages": [*state["messages"], {"role": "assistant", "content": resp["content"]}],
            "usage": u,
            "pending_request": False,
        }

    @staticmethod
    def node_reserve(state: State) -> dict[str, Any]:
        # Checkpoint before entering a potentially billable external request.
        return {"pending_request": True}

    def node_tools(self, state: State) -> dict[str, Any]:
        last = state["messages"][-1]["content"]
        evidence = dict(state["evidence"])
        usage = Usage(**state["usage"])
        results: list[dict[str, Any]] = []
        report, status, attempts = state["report"], state["status"], state["report_attempts"]
        for block in last:
            if block.get("type") != "tool_use":
                continue
            name, args, tid = block["name"], block.get("input") or {}, block["id"]
            if name == REPORT_TOOL:
                attempts += 1
                rep, err = self._validate_report(args, evidence)
                self.transcript.write("report_attempt", attempt=attempts, ok=rep is not None, error=err)
                if rep is not None:
                    report, status = rep, ("complete" if status == "running" else status)
                    results.append({"type": "tool_result", "tool_use_id": tid, "content": "Report accepted."})
                else:
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": tid,
                            "is_error": True,
                            "content": f"Report rejected, fix and resubmit: {err}",
                        }
                    )
                continue
            tool = self.by_name.get(name)
            usage["tool_calls"] += 1
            eid = f"E{len(evidence) + 1}"
            t0 = time.time()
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
            results.append(
                {"type": "tool_result", "tool_use_id": tid, "is_error": not ok, "content": f"[{eid}] {text}"}
            )
        if report is None and attempts >= self.max_report_attempts:
            status = "failed"
        return {
            "messages": [*state["messages"], {"role": "user", "content": results}],
            "evidence": evidence,
            "usage": usage,
            "report": report,
            "status": status,
            "report_attempts": attempts,
        }

    def node_nudge(self, state: State) -> dict[str, Any]:
        msg = {
            "role": "user",
            "content": "Continue the investigation with tools, or call submit_report if you are done.",
        }
        return {"messages": [*state["messages"], msg]}

    def node_force(self, state: State) -> dict[str, Any]:
        """Use the reserved final call only if all limits still allow it."""
        why = self._over_budget(state["usage"])
        if why:
            self.transcript.write("budget", reason=why)
            return {"status": "budget_exhausted", "pending_request": False}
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
        resp, u = self._call(state, msgs)
        msgs.append({"role": "assistant", "content": resp["content"]})
        out: dict[str, Any] = {
            "messages": msgs,
            "usage": u,
            "status": "budget_exhausted",
            "pending_request": False,
        }
        for block in resp["content"]:
            if block.get("type") == "tool_use" and block["name"] == REPORT_TOOL:
                rep, err = self._validate_report(block.get("input") or {}, state["evidence"])
                self.transcript.write("report_attempt", attempt="forced", ok=rep is not None, error=err)
                if rep is not None:
                    out["report"] = rep
                break
        return out

    def node_finish(self, state: State) -> dict[str, Any]:
        self.transcript.write("finish", status=state["status"], usage=state["usage"])
        return {"finished_at": time.time()}

    # ---- routing -------------------------------------------------------------

    @staticmethod
    def after_llm(state: State) -> str:
        if state["status"] == "budget_exhausted":
            return "force"
        last = state["messages"][-1]["content"]
        if any(b.get("type") == "tool_use" for b in last):
            return "tools"
        return "nudge"

    @staticmethod
    def after_tools(state: State) -> str:
        return "finish" if state["status"] in ("complete", "failed") else "llm"

    # ---- report validation ---------------------------------------------------

    @staticmethod
    def _validate_report(
        args: dict[str, Any], evidence: dict[str, dict[str, Any]]
    ) -> tuple[dict[str, Any] | None, str | None]:
        try:
            rep = IncidentReport.model_validate(args)
        except ValidationError as e:
            return None, "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:8])
        cited = set(rep.remediation.evidence_refs)
        for h in rep.hypotheses:
            cited |= set(h.evidence_for) | set(h.evidence_against)
        missing = sorted(c for c in cited if c not in evidence)
        if missing:
            return None, f"cited evidence ids that do not exist: {missing} (known: E1..E{len(evidence)})"
        return rep.model_dump(mode="json"), None

    # ---- graph ---------------------------------------------------------------

    def build(self, checkpointer: Any = None) -> Any:
        g = StateGraph(State)
        g.add_node("llm", self.node_llm)
        g.add_node("reserve", self.node_reserve)
        g.add_node("reserve_force", self.node_reserve)
        g.add_node("tools", self.node_tools)
        g.add_node("nudge", self.node_nudge)
        g.add_node("force", self.node_force)
        g.add_node("finish", self.node_finish)
        g.add_edge(START, "reserve")
        g.add_edge("reserve", "llm")
        g.add_conditional_edges(
            "llm", self.after_llm, {"tools": "tools", "nudge": "nudge", "force": "reserve_force"}
        )
        g.add_edge("reserve_force", "force")
        g.add_conditional_edges("tools", self.after_tools, {"llm": "reserve", "finish": "finish"})
        g.add_edge("nudge", "reserve")
        g.add_edge("force", "finish")
        g.add_edge("finish", END)
        return g.compile(checkpointer=checkpointer)


def initial_state(incident_id: str, first_message: str) -> State:
    return State(
        incident_id=incident_id,
        messages=[{"role": "user", "content": first_message}],
        evidence={},
        usage=_empty_usage(),
        report=None,
        status="running",
        report_attempts=0,
        started_at=time.time(),
        finished_at=None,
        pending_request=False,
    )


@contextmanager
def deadline_scope(deadline_s: float | None) -> Iterator[None]:
    """Enforce a POSIX wall-clock deadline and convert termination to cancellation."""
    if deadline_s is not None and (not math.isfinite(deadline_s) or deadline_s <= 0):
        raise ValueError("deadline must be positive and finite")
    if deadline_s is not None and threading.current_thread() is not threading.main_thread():
        raise RuntimeError("hard deadline requires the main thread")
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    old_handlers = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGALRM)}
    old_timer = signal.getitimer(signal.ITIMER_REAL)
    started = time.monotonic()
    expired = False

    def interrupt(signum: int, frame: Any) -> None:
        nonlocal expired
        if signum == signal.SIGALRM:
            expired = True
        raise InvestigationInterrupted("deadline_exceeded" if signum == signal.SIGALRM else "cancelled")

    try:
        for sig in old_handlers:
            signal.signal(sig, interrupt)
        if deadline_s is not None:
            delay = min(deadline_s, old_timer[0]) if old_timer[0] > 0 else deadline_s
            signal.setitimer(signal.ITIMER_REAL, delay)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        for sig, handler in old_handlers.items():
            signal.signal(sig, handler)
        if old_timer[0] > 0:
            remaining = old_timer[0] - (time.monotonic() - started)
            # A delivered expiration has already interrupted the outer scope.
            # Do not arm the expired one-shot again during exception cleanup.
            if remaining > 0:
                signal.setitimer(signal.ITIMER_REAL, remaining, old_timer[1])
            elif not expired:
                signal.setitimer(signal.ITIMER_REAL, 1e-6, old_timer[1])


class InvestigationInterrupted(BaseException):
    def __init__(self, status: Literal["deadline_exceeded", "cancelled"]) -> None:
        self.status = status
        super().__init__(status)


def run_single(
    inv: Investigator,
    state: State,
    messages: list[dict[str, Any]],
    checkpoint_path: str | Path | None = None,
    deadline_s: float | None = 180,
) -> tuple[dict[str, Any], Usage]:
    """Make one budget-checked request, optionally journaled for safe replay."""
    why = inv._over_budget(state["usage"])
    if why:
        raise BudgetExceeded(why)
    journal = RequestJournal(str(checkpoint_path) + ".requests.sqlite") if checkpoint_path else None
    inv.journal = journal
    try:
        if deadline_s is None:
            return inv._call(state, messages)
        with deadline_scope(deadline_s):
            return inv._call(state, messages)
    finally:
        inv.journal = None
        if journal:
            journal.conn.close()


def run(
    inv: Investigator,
    incident_id: str,
    first_message: str,
    checkpoint_path: str | Path | None = None,
    on_graph: Callable[[Any], None] | None = None,
    deadline_s: float | None = None,
) -> State:
    """Run (or resume, if a checkpoint for incident_id exists) to completion."""
    if inv.budget.reserve_final_seconds and (
        deadline_s is None or inv.budget.reserve_final_seconds >= deadline_s
    ):
        raise ValueError("finalization reserve requires a longer finite deadline")
    inv.finalization_at = (
        time.monotonic() + deadline_s - inv.budget.reserve_final_seconds
        if deadline_s is not None and inv.budget.reserve_final_seconds
        else None
    )
    try:
        with deadline_scope(deadline_s):
            return _run(inv, incident_id, first_message, checkpoint_path, on_graph)
    except (InvestigationInterrupted, RequestInterrupted) as exc:
        state = initial_state(incident_id, first_message)
        if checkpoint_path is not None:
            from langgraph.checkpoint.sqlite import SqliteSaver

            with sqlite3.connect(str(checkpoint_path), check_same_thread=False) as conn:
                snap = inv.build(SqliteSaver(conn)).get_state({"configurable": {"thread_id": incident_id}})
                if snap and snap.values:
                    state = snap.values
        state["status"] = (
            exc.status
            if isinstance(exc, InvestigationInterrupted)
            else "budget_exhausted"
            if isinstance(exc, BudgetExceeded)
            else "failed"
        )
        state["finished_at"] = time.time()
        if state.get("pending_request") and not isinstance(exc, BudgetExceeded):
            state["usage"]["cost_usd"] = None
        inv.transcript.write("finish", status=state["status"], reason=str(exc), usage=state["usage"])
        return state
    finally:
        inv.finalization_at = None


def _run(
    inv: Investigator,
    incident_id: str,
    first_message: str,
    checkpoint_path: str | Path | None,
    on_graph: Callable[[Any], None] | None,
) -> State:
    cfg = {"configurable": {"thread_id": incident_id}, "recursion_limit": 4 * inv.budget.max_llm_calls + 20}
    if checkpoint_path is None:
        graph = inv.build()
        out: State = graph.invoke(initial_state(incident_id, first_message), cfg)
        return out
    from langgraph.checkpoint.sqlite import SqliteSaver

    conn = sqlite3.connect(str(checkpoint_path), check_same_thread=False)
    journal = RequestJournal(str(checkpoint_path) + ".requests.sqlite")
    inv.journal = journal
    try:
        graph = inv.build(SqliteSaver(conn))
        if on_graph:
            on_graph(graph)
        snap = graph.get_state(cfg)
        journal.check_identity(
            incident_id, run_identity(inv, first_message), checkpoint_exists=bool(snap.values)
        )
        resume = bool(snap and snap.values and snap.next)
        if snap and snap.values and not snap.next:  # already finished
            done: State = snap.values
            return done
        res: State = graph.invoke(None if resume else initial_state(incident_id, first_message), cfg)
        return res
    finally:
        inv.journal = None
        journal.conn.close()
        conn.close()
