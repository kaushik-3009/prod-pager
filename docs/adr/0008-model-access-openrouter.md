# ADR-0008: Model access through OpenRouter, with providers pinned per run

Status: Accepted (2026-11-10, updated 2026-11-17)

## Context
The benchmark needs at least two models behind one client. All recorded live
runs go through OpenRouter, using `z-ai/glm-5.3-flash` (served by Morph, Relace
or Darkbloom, with different quantisation), `anthropic/claude-haiku-5.5` and
MiMo-v2.6-flash. Provider availability varies: the first Relace smoke call was
rate-limited, and Darkbloom returned HTTP 429 on later calls (E11, E13a).

## Decision
- `pageragent/openrouter.py` is an OpenAI-compatible chat client. The loop keeps
  Anthropic-style blocks and translation happens at the edge, so transcripts
  replay the same for every backend. The key comes from `OPENROUTER_API_KEY`.
- Routing sets `provider.order` to the providers chosen for the run,
  `allow_fallbacks: false` and `require_parameters: true`. A request cannot land
  on another provider or on one that ignores `tools`. Each run names its
  providers; matched runs reuse recorded specs and compare one provider at a time.
- Every response records the `provider` and `model` that answered and
  `usage.cost_usd`. Costs in EVIDENCE come from these fields, not list prices.
- Retries are bounded: 3 HTTP attempts per model call, 180 s per request,
  exponential backoff from 2 s. An incident is never silently rerun. A failed
  call is recorded as a crash, not as a wrong answer.
- Prompts, tools, budgets, faults, load profiles and noise plans stay unchanged
  across providers and models.

## Consequences
- Quantisation is a confound. A GLM score is "GLM-5.3-flash as served by
  Morph/Relace/Darkbloom"; per-incident provider is in each transcript.
- Reasoning text is stored in the transcript but not sent back to the model.
- A cross-model comparison is valid only with the same prompt, tools, budgets
  and incidents.
- Cost bounds rely on advertised prices. Failed requests can still be billed, so
  a ledger lists unknown requests with their reservation instead of treating
  them as free.
- The forced final call can exceed the investigative call count by one, so a
  strict total-call cap is not enforced.

Evidence: E11 (first live runs), E14 (100-incident campaign).
