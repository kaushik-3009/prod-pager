# ADR-0007: Durable investigations with LangGraph + SQLite checkpointer (provisional)

- Status: **Proposed**. Final decision at M5. If a "project A" durable-workflow
  engine exists, it gets evaluated against this.

## Context
An investigation is a multi-minute loop of LLM calls and tool calls. A crash in the
middle (process kill, laptop sleep, API outage) must not lose work or duplicate
side effects. The only side effect is creating a `ProposedAction`, because the
agent can't execute anything (DESIGN I1).

## Options
| Option | Durability model | Ops cost | Fit |
|---|---|---|---|
| LangGraph + `SqliteSaver` | Checkpoint after each node. Resume by `thread_id`. | One file, zero services | Good. Memory-free. |
| Temporal | Event-sourced history, deterministic replay | Server + DB, ~300–500 MB+ | Overkill here, and too heavy for this host |
| Hand-rolled step log in SQLite | Whatever we build | Low | Reinvents checkpointing |

## Decision (provisional)
LangGraph `StateGraph` with a SQLite checkpointer, using `thread_id = incident_id`.
LLM calls and tool calls are separate nodes, so a crash after a tool call does not
re-run the LLM call that requested it. `ProposedAction.id` is a deterministic hash
of `(incident_id, step_index)`, and inserts are `INSERT OR IGNORE`, so a replayed
node cannot create a duplicate proposal.

## Known weaknesses
- Checkpoint granularity is per node. A crash *during* an LLM call re-issues that
  call, so you pay for the tokens twice. That is acceptable, and token accounting
  records both calls.
- SQLite is single-writer. That's fine because the benchmark runs incidents sequentially.
