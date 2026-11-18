# ADR-0007: Agent loop: LangGraph with SQLite checkpoints, evidence ids, report as a tool

Status: Accepted (2026-11-06)

## Context
An investigation is a multi-minute loop of model and tool calls. A crash must not
lose work or duplicate side effects, and the report must be scorable exactly,
cite only evidence that exists, respect hard budgets, and never see ground truth.
Temporal would need a server and 300-500 MB; a hand-rolled step log reinvents
checkpointing.

## Decision
1. **LangGraph `StateGraph` with a SQLite checkpointer**, `thread_id` equal to the
   incident id. Model calls and tool calls are separate checkpointed nodes
   (llm, tools, nudge, force, finish), so a crash after a tool call does not
   re-pay for the model call that requested it.
2. **Evidence ids.** Every tool result is numbered (E1, E2, ...) in the text the
   model sees. A report is accepted only if every cited id exists; otherwise it
   returns as an error and the model gets 3 attempts before the incident is
   marked `failed`.
3. **The report is a tool call** (`submit_report`) validated by pydantic.
   `root_cause.mechanism` and `remediation.action_type` are closed enums, so
   scoring is exact match. Forced tool choice is not available on current
   models, so the prompt and the nudge node steer the model to submit.
4. **Budgets are checked before every model call.** Superseded in part by
   [ADR-0010](0010-forced-report-and-submission-rules.md). On exhaustion one extra
   "best current hypothesis" call is made and the status is `budget_exhausted`,
   which scores as incorrect.
5. **Tool outputs are capped at 6,000 characters.** Series are summarised (min,
   max, p50, p99, change points) and logs clustered into templates. Raw output
   goes to the transcript only.
6. **Read-only and truth-free, enforced by tests.** `pageragent` carries its own
   copy of the taxonomy, a test keeps it identical to `pagerbench`, and another
   test asserts it never imports `pagerbench`. Database access uses a `pager_ro`
   role with `default_transaction_read_only`. Runbooks are generic per alert.
7. The only side effect is creating a `ProposedAction`. Its id is a hash of
   `(incident_id, step_index)` and inserts are `INSERT OR IGNORE`, so a replayed
   node cannot create a duplicate.

## Consequences
- Replay is exact: `ScriptedModel.from_transcript` feeds recorded responses
  through the same graph, so replay and kill-and-resume tests need no network.
- A crash during a model call re-issues it, so those tokens are paid twice.
  Accounting records both calls.
- The evidence-id check catches invented citations, not a real id cited for the
  wrong claim.
- A very broad query loses detail under the 6,000-character cap. The model is
  told when output was truncated.
- SQLite is single-writer, which is fine because incidents run sequentially.
