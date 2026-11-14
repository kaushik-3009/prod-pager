# Continuation plan — proposed, not executed

**Superseded proposal.** The user subsequently selected a distinct 20-attempt
follow-up. Its active scope, selection, conditions and budget are in
[MIMO20_PROTOCOL.md](MIMO20_PROTOCOL.md). The larger options below were not
launched under this proposal.

**The currently authorized ceiling is $2 in new paid charges.** The estimate
below exceeds that ceiling for all three MiMo reference conditions across all
100 planned specifications. Do not silently reduce the reference cohort or
start paid work on the assumption that it will fit. The options below are for
review; no continuation, new result, or additional spending is asserted here.

## Proposed cohorts

- Retain all 222 existing GLM condition observations on the 74 detected faults,
  including budget exhaustions, deadlines, invalid reports and provider errors.
  Preserve the five HTTP 402 failures in physical case 076 and the separate
  pre-injection cancellation at index 077. Do not automatically retry either.
- Continue GLM only for the 22 original unrun specifications at indices 078–099,
  preserving the original specification, seeds and limits. Keep undetected,
  invalid, failed, cancelled and unrun outcomes visible. Do not repeat completed
  physical attempts to replace historical failures.
- Retest the reference conditions using `xiaomi/mimo-v2.6-flash` under tool
  agent, single prompt and no-runbooks on all 100 original specifications as a
  separately labeled cohort. Interactive tools require the faults to be live,
  so this requires new physical injections. Its comparison with historical GLM
  is matched on planned specification and seed, not the same contemporaneous
  fault or identical observations. Subject to an explicit execution plan,
  the 22 remaining GLM observations can be paired prospectively with MiMo on
  the same ongoing physical faults; preserve condition order, resource limits,
  timing and any changes to the protocol. Index 077 in the historical GLM
  cohort remains cancelled and is not backfilled by the reference run.
- Make no new Haiku, Kling, or Jev calls under this proposal. Keep the historical
  Haiku and GLM records unchanged and distinguish the original six-observer
  attempt, the amended historical cohort and any future cohort.
- Liquid `liquid/d1.1` is an **optional post-hoc shadow decision layer**. It
  must be separately labeled, bounded and evaluated; its output cannot alter
  historical reports, scores, evidence or denominators. Its available decision
  API is typed and differs from ordinary chat; a public endpoint listing alone
  does not establish that it works with the existing client. No D1.1 trial or
  additional budget is assumed below.

## Local observations and arithmetic

The saved partial cohort contains 77 injected attempts, 74 detected, one
pre-injection cancellation and 22 unrun specifications. Parsed non-replayed
response totals across the three historical GLM conditions are 3,720,001
uncached input tokens, 773,278 output tokens and 23,220,672 cache-read tokens.
The corresponding three Haiku conditions used 16,328,140 uncached input tokens,
1,521,417 output tokens and zero recorded cache-read tokens. These numbers cover
successful parsed responses, not unknown or failed request charges. The saved
ledger retained 25 unknown Morph reservations and five unknown Anthropic
reservations; they are not treated as free requests.

The OpenRouter adapter records `input_tokens` as prompt tokens **less** cache
reads and records cache reads separately (`agent/pageragent/openrouter.py`).
Consequently these formulas add the uncached-input and cache-read terms; they
do not subtract cache reads again. For prices in dollars per million tokens:

```text
historical usage repriced = (uncached_input × input_price
                           + output × output_price
                           + cached_read × cache_price) / 1,000,000
22 GLM physical attempts = historical GLM repriced × 22 / 77
100 MiMo physical attempts = historical Haiku usage at MiMo prices × 100 / 77
```

The denominator 77 includes three physical detection misses, and estimates the
number of investigations assuming that same detection proportion. As a second
scenario, dividing by 74 assumes every future physical case detects. Both are
simple projections from a partial sample, not spending guarantees. They do not
include unknown requests, the optional D1.1 layer, provider pricing changes or
other new paid calls.

On 2026-11-14, public OpenRouter provider endpoint listings were inspected with
read-only GETs. The observed per-million-token prices were:

| Model / provider | Uncached input | Output | Cache read |
|---|---:|---:|---:|
| GLM-5.3-flash / Morph | $0.099 | $0.105 | $0.042 |
| GLM-5.3-flash / Relace | $0.0399 | $0.0784 | $0.030 |
| GLM-5.3-flash / Darkbloom | $0.065 | $0.180 | $0.012 |
| MiMo-v2.6-flash / Darkbloom | $0.100 | $0.280 | $0.0028 |
| MiMo-v2.6-flash / DeepInfra or Xiaomi | $0.140 | $0.280 | $0.0028 |
| Liquid D1.1 / Liquid | $0.020 | $0 | Not established here |

Sources: [GLM provider endpoints](https://openrouter.ai/api/v1/models/z-ai/glm-5.3-flash/endpoints),
[MiMo provider endpoints](https://openrouter.ai/api/v1/models/xiaomi/mimo-v2.6-flash/endpoints),
and [Liquid D1.1 endpoints](https://openrouter.ai/api/v1/models/liquid/d1.1/endpoints).
D1.1 appeared in its endpoint listing, but not in the generic model listing at
that observation time. Provider availability and advertised prices can change.

## Forecast against the $2 ceiling

| Proposed work | Same historical detection proportion | Every future case detected |
|---|---:|---:|
| GLM 22, Morph current advertised prices | $0.407 | $0.424 |
| MiMo 100, three conditions, Darkbloom advertised prices | $2.674 | $2.782 |
| MiMo 100, three conditions, DeepInfra/Xiaomi advertised prices | $3.522 | $3.665 |
| **GLM Morph + MiMo Darkbloom** | **$3.081** | **$3.206** |
| **GLM Morph + MiMo DeepInfra/Xiaomi** | **$3.929** | **$4.088** |

A planning range of roughly **$3.1–$4.1 plus unknowns** therefore covers these
price and detection scenarios; it is not an invoice cap. At the actual
historical parsed GLM response costs, rather than repricing tokens at the latest
Morph rates, the 22-case estimate is $0.387–$0.403. Extrapolating the retained
unknown GLM reservation amounts adds approximately $0.071–$0.074 for those 22
cases; this is a conservative local allowance, not a measurement of their
future or historical billing. The $2 ceiling remains in force unless changed.

The MiMo estimate uses Haiku's observed token volumes as a proxy. MiMo can take
a different number of calls, produce different output lengths, trigger different
validation retries, and have different caching, provider quantization, latency
or availability. Historical Haiku cache reads were zero, so the estimate does
not assume MiMo cache savings. Darkbloom's advertised lower price does not prove
that its capacity or behavior will match other providers. GLM prices for Relace
and Darkbloom are included for transparency, not authorization to switch the
historical Morph pin. A hard local budget needs an enforceable per-request
reservation and correct prices for the chosen endpoint; advertised token prices
and a forecast do not guarantee an invoice ceiling.

If the user later chooses a smaller reference cohort, one option is a
**prospectively selected 40-specification MiMo subset**, preserving the full
selection rule and reporting all excluded specifications. At the same simple
77-attempt rate, MiMo's three conditions would estimate $1.070 at Darkbloom or
$1.409 at DeepInfra/Xiaomi, plus approximately $0.407 for the 22 GLM cases and
unknowns. This is an option for a later decision, not an approved substitution
for the full 100-case reference; its uncertainty and reduced coverage must be
reported.
