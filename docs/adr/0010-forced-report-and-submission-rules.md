# ADR-0010: A report on every limit, and strict submission rules

Status: Accepted (2026-11-18)

## Context
In E14 the GLM tool loop scored 14 of 74 against 35 of 74 for its own single
prompt. The transcripts show three causes that are about the harness, not the
model:

1. **The request-size cap counted bytes that were never sent.** The cap
   measured the Anthropic-style message list, which keeps the model's
   `thinking` blocks. The OpenRouter client drops them before sending. In the
   74 GLM tool-agent transcripts, thinking was 42% of assistant bytes. The 22
   runs that ended on the 64 KiB cap (20 directly, 2 on the forced call after
   the call limit) were 65,574 to 69,718 bytes, at most 6.4% over (E21).
2. **The size cap ended runs with no report at all.** It raised inside the
   model call, so the run never reached the `force` node that the call limit
   uses.
3. **Agents guessed metric names**, and our own `promql_instant` description
   suggested `http_requests_total`, which the lab does not export.

Two scoring losses came from free text in fields that are matched exactly:
prose in citation lists (most Haiku single-prompt failures), and a correct
fix in incident 029 whose target was a sentence starting with `postgres`.

## Decision
1. **Measure what is sent.** A model client may define `request_bytes`; the
   OpenRouter client measures the JSON body it would POST. Other clients keep
   the envelope measure. The cap value (64 KiB) does not change.
2. **Every limit routes to `force`.** Call limit, token and cost limits, the next
   request being over the size cap, and an optional `finalize_after_s` mark
   all end the investigation in `force`. There the model is offered only
   `submit_report`; old tool results are replaced, oldest first, by a stub that
   keeps their `[En]` id until the request fits; a rejected report gets one
   repair call if the budget allows. Status stays `budget_exhausted`.
3. **Warn before the limit.** When four or fewer calls remain, the request
   is above 80% of the size cap, or 75% of `finalize_after_s` has passed, the
   tool results carry a one-line budget note, so the model can submit while
   the run can still end `complete`.
4. **Submission rules, not stored-model rules.** At submission, citations
   must match `^E[1-9][0-9]*$` and `remediation.target` must be one bare
   identifier (`^[A-Za-z0-9_.:*/-]+(=(true|false))?$`). The patterns are in the
   tool schema the model sees and the rejection message says what to put where
   (pids, versions and SQL go in `params`). The stored `IncidentReport` model
   is unchanged, so archived reports still load and rescore identically
   (checked on the E14 archive: same scorecard, paths aside; E21).
5. **`metrics_list`** (Prometheus `label/__name__/values` and `metadata`, GET
   only) lists the names that exist, recording rules first, and the prompt
   says not to guess.

## Consequences
- The strict score is unchanged: it still requires status `complete`, so a
  forced report counts as wrong. This is deliberate. Changing the metric after
  seeing E14 would move the goalposts. Forced reports still matter to the
  human on call, and the scorecard keeps reporting valid reports and
  service and mechanism matches for every status.
- Results from runs before this change are not comparable on "valid report"
  rates for the tool loop: more runs now end with a report.
- `finalize_after_s` resembles the time reserve that made no difference for
  MiMo in E18. It is off by default and is used only where it is measured.
  MiMo's requests took tens of seconds; GLM's take a few.
- A model that ignores the size warning loses detail: forced reports may cite
  results whose text was elided. The ids stay valid; the evidence remains in
  the transcript.
