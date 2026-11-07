# ADR-0013: Agent loop, evidence ids and the report-as-tool contract

- Status: Accepted (2026-11-06, M3)

## Context
M3 needs an agent that investigates a live incident with read-only tools and
produces a report that can be scored exactly (DESIGN I6). It also has to cite
real evidence (I2), respect hard budgets (I7), and survive crashes (I8, ADR-0007).

## Decisions
1. **Manual loop in LangGraph, not the SDK tool runner.** LLM calls and tool
   calls are separate checkpointed nodes, so a crash after a tool call does not
   re-pay for the LLM call that requested it. The SDK runner hides that
   boundary. The graph has five nodes: llm, tools, nudge, force, finish.
2. **Every tool result is numbered evidence (E1, E2, ...).** The id is printed
   in the tool result the model sees. A report is accepted only if every id it
   cites exists. Otherwise it is returned as an error tool_result, and the model
   gets 3 attempts before the incident is marked `failed`. This makes I2
   mechanical rather than a matter of trust.
3. **The report is a tool call (`submit_report`) validated by pydantic.**
   `root_cause.mechanism` and `remediation.action_type` are closed enums, so
   scoring is exact match (I6). Forced tool choice isn't available on current
   models, so the prompt and the nudge node steer the model to submit.
4. **Budgets are checked before every LLM call.** On exhaustion, one extra
   "best current hypothesis" call is made and the status is `budget_exhausted`,
   which scores as incorrect (I7).
5. **Tool outputs are capped at 6,000 characters each.** Series are summarized
   (min/max/p50/p99 and change points) and logs are clustered into templates.
   The raw output goes to the transcript only.
6. **Ground-truth isolation is enforced by tests.**
   - The agent package has its own copy of the taxonomy. A test asserts the copy
     is identical to the bench's, and another asserts the agent never imports
     `pagerbench` (I3).
   - DB access goes through a `pager_ro` role with
     `default_transaction_read_only`.
   - Runbooks are generic per-alert guides and were checked for fault-specific
     terms.
7. **Model defaults:**
   - Model `claude-opus-5-5` at effort `medium`, with automatic prompt caching
     (the system prompt and tool list are static).
   - Server-side refusal fallback is enabled (`fallbacks: "default"`). Each
     transcript entry records the model that actually answered, so a fallback
     turn is visible when scoring per model.

## Consequences
- Replay is exact: `ScriptedModel.from_transcript` feeds recorded responses back
  through the same graph. Replay tests and the kill-and-resume test need no
  network.
- The evidence-id check catches invented citations. It cannot catch a real id
  cited for the wrong claim. That is a scoring and human-review concern, not a
  validator one.
- With the 6,000-character cap, a very broad query loses detail. The model is
  told when output was truncated.
