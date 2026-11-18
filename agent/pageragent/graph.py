"""The investigation loop as a checkpointed LangGraph (ADR-0007).

    llm ──tool_use──▶ tools ──▶ llm ... ──submit_report(valid)──▶ finish
     │                                    limit hit ──▶ force ──▶ finish
     └─no tool call──▶ nudge ──▶ llm

A limit (calls, tokens, cost reservation, next request too large, or the
`finalize_after_s` time mark) routes to `force`, which offers only
submit_report, shortens old tool results until the request fits, and allows one
repair of a rejected report. A forced report keeps status `budget_exhausted`.

LLM calls and tool calls are separate nodes, so a crash after a tool call
resumes without re-running it. Node outputs are JSON, so they checkpoint in
SQLite. Each tool result is numbered as evidence (E1, E2, ...); a report is
accepted only if every id it cites exists (DESIGN I2).

Billing: one `Investigator.call` is one provider request. Budgets are checked
before it, it is journaled so a resume never pays twice, and nothing retries
it: a failed request ends the run as failed. Its cost is known when the provider
answered with an error status; otherwise it may have been billed and the run's
cost becomes unknown.
"""

from __future__ import annotations

import json
import math
import signal
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from .checkpoint import BudgetExceeded, Checkpoint, RequestInterrupted, digest
from .llm import ModelClient
from .schema import report_tool_schema, validate_report
from .tools.base import Tool
from .transcript import Transcript

REPORT_TOOL = "submit_report"
MAX_REPORT_ATTEMPTS = 3
FORCE_ATTEMPTS = 2  # the forced report, plus one repair if it is rejected
WARN_CALLS_LEFT = 4  # tell the model how many calls remain from this point
WARN_BYTES_FRACTION = 0.8
ELIDED = "[result elided to fit the request size budget; cite it by its id if you saw it]"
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
    finalize_after_s: float | None = None  # after this many seconds, stop investigating and report

    def __post_init__(self) -> None:
        if self.max_llm_calls < 1:
            raise ValueError("max_llm_calls must be positive")
        if self.max_request_bytes < 1:
            raise ValueError("max_request_bytes must be positive")
        if self.finalize_after_s is not None and (
            not math.isfinite(self.finalize_after_s) or self.finalize_after_s <= 0
        ):
            raise ValueError("finalize_after_s must be positive and finite")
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
    cost_usd: float | None  # None once any request's cost is unknown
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
    error: dict[str, Any] | None  # the failed model request, if that ended the run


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
            cost_usd=0.0,
            model_calls=[],
        ),
        report=None,
        status="running",
        report_attempts=0,
        started_at=time.time(),
        finished_at=None,
        error=None,
    )


class InvestigationInterrupted(BaseException):
    def __init__(self, status: Literal["deadline_exceeded", "cancelled"]) -> None:
        self.status = status
        super().__init__(status)


class ModelCallFailed(RequestInterrupted):
    """The model request raised. `cost_usd` is None when the request may have been billed."""

    def __init__(self, error: dict[str, Any], cost_usd: float | None) -> None:
        self.error, self.cost_usd = error, cost_usd
        super().__init__(f"{error['type']}: {error['message']}")


def model_config(model: ModelClient) -> dict[str, Any]:
    keys = ["name", "effort", "max_tokens", "providers"]
    if hasattr(model, "allow_provider_fallbacks"):
        keys.append("allow_provider_fallbacks")
    return {key: getattr(model, key, None) for key in keys}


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
        try:
            signal.setitimer(signal.ITIMER_REAL, 0)
        finally:  # an alarm already due may fire here; restore the handlers regardless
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
        self.report_def: dict[str, Any] = {
            "name": REPORT_TOOL,
            "description": "Submit the final incident report. Call this exactly once, when the root "
            "cause is supported by evidence ids from earlier tool results (E1, E2, ...). "
            "If evidence is weak, still submit, with lower confidence and the gaps in `unknowns`.",
            "input_schema": report_tool_schema(),
        }
        self.tool_defs: list[dict[str, Any]] = [
            {"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools
        ] + [self.report_def]
        self.in_flight = False  # a request was sent and may be billed, but has not returned
        self.last_usage: Usage | None = None  # usage including the latest response, before state has it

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

    def request_bytes(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> int:
        """Size of the request the backend will send. A client that drops blocks before sending
        (OpenRouter drops thinking) measures its own body; otherwise the Anthropic-style envelope."""
        tools = self.tool_defs if tools is None else tools
        measure = getattr(self.model, "request_bytes", None)
        if callable(measure):
            return int(measure(self.system_prompt, messages, tools))
        envelope = {"system": self.system_prompt, "messages": messages, "tools": tools}
        return len(json.dumps(envelope, ensure_ascii=True).encode())

    def time_up(self, state: State) -> bool:
        mark = self.budget.finalize_after_s
        return mark is not None and time.time() - state["started_at"] >= mark

    def call(
        self, state: State, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None
    ) -> tuple[dict[str, Any], Usage]:
        """Make one budget-checked, journaled model request; return the response and updated usage."""
        tools = self.tool_defs if tools is None else tools
        if why := self.over_budget(state["usage"]):
            raise BudgetExceeded(why)
        size = self.request_bytes(messages, tools)
        if size > self.budget.max_request_bytes:
            raise BudgetExceeded(f"request envelope {size} bytes exceeds {self.budget.max_request_bytes}")
        incident, ordinal = state["incident_id"], state["usage"]["llm_calls"] + 1
        request_hash = digest([model_config(self.model), self.system_prompt, messages, tools])
        resp = self.checkpoint.reserve(incident, ordinal, request_hash) if self.checkpoint else None
        replayed = resp is not None
        if resp is None:
            self.transcript.write("request_attempt", step=ordinal, cost_usd=None)
            self.in_flight = True
            try:
                resp = self.model.create(self.system_prompt, messages, tools)
            except Exception as exc:
                raise self._failed(exc) from exc
            except BaseException:
                self.transcript.write("request_failed", cost_usd=None)
                raise
            if self.checkpoint:
                self.checkpoint.complete(incident, ordinal, resp)
        else:
            self.transcript.write("request_replayed", step=ordinal)
        u = _add_usage(state["usage"], resp)
        self.last_usage = u  # the guard reads this if the run is interrupted before the node returns
        self.in_flight = False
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

    def _failed(self, exc: Exception) -> ModelCallFailed:
        """Record a request that raised. An error status means the provider answered: cost is known."""
        status = getattr(exc, "status_code", None)
        status = status if isinstance(status, int) and not isinstance(status, bool) else None
        error = {"type": type(exc).__name__, "status_code": status, "message": str(exc)[:500]}
        cost = None
        if status is not None:
            cost = _cost(getattr(exc, "cost_usd", 0.0))
            self.in_flight = cost is None
        self.transcript.write("request_failed", cost_usd=cost, error=error)
        return ModelCallFailed(error, cost)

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
        if why is None and (size := self.request_bytes(state["messages"])) > self.budget.max_request_bytes:
            why = f"request envelope {size} bytes exceeds {self.budget.max_request_bytes}"
        if why is None and self.time_up(state):
            why = f"finalize_after_s {self.budget.finalize_after_s} reached"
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
        if report is None and status == "running" and (note := self.budget_note(state, usage, results)):
            results.append({"type": "text", "text": note})
        return {
            "messages": [*state["messages"], {"role": "user", "content": results}],
            "evidence": evidence,
            "usage": usage,
            "report": report,
            "status": status,
            "report_attempts": attempts,
        }

    def budget_note(self, state: State, usage: Usage, results: list[dict[str, Any]]) -> str | None:
        """A warning when the run is close to a limit, so the model can submit before it is forced."""
        b = self.budget
        left = b.max_llm_calls - 1 - usage["llm_calls"]  # the last call is reserved for the forced report
        msgs = [*state["messages"], {"role": "user", "content": results}]
        size = self.request_bytes(msgs)
        reasons = []
        if left <= WARN_CALLS_LEFT:
            reasons.append(f"{max(left, 0)} model calls left")
        if size >= WARN_BYTES_FRACTION * b.max_request_bytes:
            reasons.append(f"request size {size} of {b.max_request_bytes} bytes")
        if b.finalize_after_s is not None and time.time() - state["started_at"] >= 0.75 * b.finalize_after_s:
            reasons.append("investigation time nearly used")
        if not reasons:
            return None
        return f"Budget: {'; '.join(reasons)}. Call submit_report soon with what the evidence supports."

    def fit(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Elide tool results, oldest first, until the request fits the size cap. Keeps the [En] ids."""
        msgs = [dict(m) for m in messages]
        for i, m in enumerate(msgs):
            if self.request_bytes(msgs, tools) <= self.budget.max_request_bytes:
                break
            if m["role"] != "user" or not isinstance(m["content"], list):
                continue
            blocks = []
            for b in m["content"]:
                if b.get("type") == "tool_result" and isinstance(b.get("content"), str):
                    head = b["content"].split(" ", 1)[0]
                    eid = head if head.startswith("[E") and head.endswith("]") else ""
                    b = {**b, "content": f"{eid} {ELIDED}".strip()}
                blocks.append(b)
            msgs[i] = {**m, "content": blocks}
        return msgs

    @staticmethod
    def node_nudge(state: State) -> dict[str, Any]:
        text = "Continue the investigation with tools, or call submit_report if you are done."
        return {"messages": [*state["messages"], {"role": "user", "content": text}]}

    def node_force(self, state: State) -> dict[str, Any]:
        """Spend the remaining calls (at most FORCE_ATTEMPTS) on a report, with submit_report as the
        only tool. Each call goes through the journal, so a resumed run replays rather than repays."""
        tools = [self.report_def]
        msgs = list(state["messages"])
        note = (
            "Investigation limit reached. Call submit_report now with your best current hypothesis, "
            "confidence reflecting the uncertainty. No other tool is available."
        )
        out: dict[str, Any] = {"messages": msgs, "status": "budget_exhausted"}
        usage = state["usage"]
        for attempt in range(1, FORCE_ATTEMPTS + 1):
            if why := self.over_budget(usage):
                self.transcript.write("budget", reason=why)
                break
            msgs = self._with_note(msgs, note)
            msgs = self.fit(msgs, tools)
            if (size := self.request_bytes(msgs, tools)) > self.budget.max_request_bytes:
                self.transcript.write("budget", reason=f"forced request {size} bytes does not fit")
                break
            resp, usage = self.call({**state, "usage": usage}, msgs, tools)
            msgs = [*msgs, {"role": "assistant", "content": resp["content"]}]
            out.update(messages=msgs, usage=usage)
            calls = [b for b in resp["content"] if b.get("type") == "tool_use"]
            report_call = next((b for b in calls if b["name"] == REPORT_TOOL), None)
            if report_call is None:
                err = "no submit_report call"
            else:
                rep, problem = self.submit(
                    report_call.get("input") or {}, state["evidence"], f"forced-{attempt}"
                )
                if rep is not None:
                    out["report"] = rep
                    break
                err = problem or "report rejected"
            # Answer every tool call so the conversation stays well formed, then ask again.
            results = [
                _tool_result(
                    b["id"],
                    f"Report rejected, fix and resubmit: {err}"
                    if b is report_call
                    else "Not available: only submit_report can be called now.",
                    True,
                )
                for b in calls
            ]
            msgs = [*msgs, {"role": "user", "content": results}] if results else msgs
            note = f"Report not accepted ({err}). Call submit_report now."
        return out

    @staticmethod
    def _with_note(msgs: list[dict[str, Any]], note: str) -> list[dict[str, Any]]:
        msgs = list(msgs)
        if msgs and msgs[-1]["role"] == "user":
            content = msgs[-1]["content"]
            content = content if isinstance(content, list) else [{"type": "text", "text": content}]
            msgs[-1] = {"role": "user", "content": [*content, {"type": "text", "text": note}]}
        else:
            msgs.append({"role": "user", "content": note})
        return msgs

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
            done = state["finished_at"] is not None or state["status"] == "complete"
            if isinstance(exc, InvestigationInterrupted) and done:
                # The report was already accepted; a late signal does not change the outcome.
                if state["finished_at"] is None:  # interrupted inside the finish node
                    state["finished_at"] = time.time()
                    self.transcript.write("finish", status=state["status"], usage=state["usage"])
                return
            if self.last_usage and self.last_usage["llm_calls"] > state["usage"]["llm_calls"]:
                state["usage"] = self.last_usage  # a billed response the graph had not yet recorded
            unknown_cost = self.in_flight
            if isinstance(exc, InvestigationInterrupted):
                state["status"] = exc.status
            elif isinstance(exc, BudgetExceeded):
                state["status"] = "budget_exhausted"
            else:
                state["status"] = "failed"
                if isinstance(exc, ModelCallFailed):
                    state["error"] = exc.error
                    total = state["usage"]["cost_usd"]
                    if exc.cost_usd is not None and total is not None:
                        state["usage"]["cost_usd"] = total + exc.cost_usd
                else:
                    unknown_cost = True  # the journal holds a request whose outcome is unknown
            if unknown_cost:
                state["usage"]["cost_usd"] = None  # a request may have been billed
            self.in_flight = False
            state["finished_at"] = time.time()
            self.transcript.write(
                "finish", status=state["status"], reason=str(exc), error=state["error"], usage=state["usage"]
            )
