# ADR-0014: OpenRouter backend, GLM-5.3-flash via Relace with Morph as backup

- Status: Accepted (2026-11-10). Implemented, **not yet run live**.

## Context
M3 needs a first real model run and M4 needs at least two models. No Anthropic
key is available on the dev machine. The user supplied an OpenRouter key plan
and chose `glm-5.3-flash` with Relace as the provider and Morph as the backup.

I checked OpenRouter's public listing on 2026-11-10
(`/api/v1/models/z-ai/glm-5.3-flash/endpoints`, no key needed):
- The model id is `z-ai/glm-5.3-flash` (1,048,576-token context, supports `tools`).
- Both providers exist and support tool calls: Relace (`relace/fp4`, fp4) and
  Morph (`morph/fp8`, fp8). Listed prices per million tokens, input/output:
  Relace $0.0335 / $0.083, Morph $0.06 / $0.122. These are list prices, not
  measured cost.

## Decision
- `pageragent/openrouter.py` adds `OpenRouterModel`, an OpenAI-compatible chat
  client. The loop keeps its Anthropic-style blocks; translation happens at the
  edge, so transcripts replay the same way for every backend.
- Request routing: `provider: {order: ["relace", "morph"], allow_fallbacks: false,
  require_parameters: true}`. Relace is tried first, Morph second, and nothing
  else, so a request cannot silently land on another provider. `require_parameters`
  skips any provider that would ignore `tools`.
- Select with `--backend openrouter` (default model `z-ai/glm-5.3-flash`,
  override providers with `--providers`). Key comes from `OPENROUTER_API_KEY`.
- Every response records the `provider` and `model` that answered, and
  `usage.cost_usd` when OpenRouter returns it, so cost in EVIDENCE is measured,
  not computed from list prices.

## Consequences
- **Quantization is a confound.** Relace serves fp4 and Morph fp8. A score from
  this model is "GLM-5.3-flash as served by Relace/Morph", and a run that
  mixes the two providers must say so. Per-incident provider is in the
  transcript, so scorecards can split by provider.
- The reasoning text returned by the model is stored in the transcript but not
  sent back. Models that need reasoning passed back may do worse; test it.
- Provider-level availability is outside our control. The 2-provider list can
  fail together; the client retries 429/5xx three times and then raises, and
  the incident is recorded as an agent crash, not a wrong answer.
- Not verified live: the exact response shape, `reasoning` and `usage` options,
  and tool-call argument quality. The 8 unit tests mock the transport.
- Comparing this model against Claude is only fair with the same prompt, tools,
  budgets and incidents. The test agenda is in docs/handoff.md.
