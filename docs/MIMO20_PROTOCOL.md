# Twenty-fault reference and decision-check protocol

Prepared 2026-11-14 before launching the reference campaign. This is the active
follow-up scope; the earlier 100-attempt proposal in CONTINUATION_PLAN remains
historical. The original GLM/Haiku campaign and its funding-stop results are
unchanged.

## Question and workflow

Can a read-only tool-using investigator identify injected service failures more
reliably than a single-prompt evidence bundle, and what changes when runbooks are
removed? Reuse the recorded GLM observations and obtain a new MiMo reference on
the same selected specifications. Separately ask Liquid whether a completed
report is supported by its cited evidence. That shadow decision neither changes
the investigation nor approves an action, and is not the ground-truth scorer.

## Selection fixed before new outcomes

Source: `m4-release100-p2-20261111`, launched from
`49debac6be322608c1f9900305ac857c4f2268bd`. Select exactly one of each of the 20
portable fault families among planned indices 0–76. A deterministic dynamic
program minimizes squared deviation from load counts 7/7/6 and noise counts
6/9/5, with lexicographic index ties in manifest fault order. Selection uses only
manifest specification fields, never reports, scores, detection outcomes or
ground truth. Execution subsequently verifies that every chosen attempt was
injected and has a uniquely identifiable historical GLM comparison row.

Selected indices: **0, 1, 2, 4, 8, 9, 11, 13, 14, 24, 25, 26, 33, 34, 38, 39,
44, 52, 61, 72**. Achieved load counts: low 7, medium 7, high 6; noise counts:
zero 6, one 9, two 5. Immutable selection SHA-256:
`37465edd8a343ce30b7a58c1df11e81a53715c4c106969c18fd5b3eeaf5035d4`.

## Conditions and budget

Run `xiaomi/mimo-v2.6-flash` with medium reasoning on OpenRouter, allowing only
Darkbloom, Xiaomi and DeepInfra routes, in this order with provider fallback.
Three conditions: tool agent with runbooks, single-prompt baseline, and tool
agent without runbooks. No new Haiku or GLM requests are part of this campaign.
Each incident is physically replayed once; its conditions share that live
fault. At most two conditions observe concurrently. Physical incidents run
serially behind a lab-wide controller lock.

Keep the historical prompt, tool schema, tool registry and baseline policy
hashes identical, fail closed on drift, and archive the original source
manifest, campaign, scorecard, selection and public price snapshot before the
first fault. Preserve spec seeds, load, noise, timing, 30 model-call cap,
120-second investigation deadline, 4096 output-token cap and 64 KiB serialized
request limit. One HTTP attempt per model call; failures remain outcomes.

New spending allocations: **$1.50 MiMo campaign, $0.25 cumulative Liquid
reviews, $0.25 compatibility buffer; $2 total**. MiMo reserves $0.011 per request
and $0.33 per investigation, subject to the campaign cap. These conditional
bounds use the saved advertised prices and bounded request envelope; they are
not an account invoice guarantee. Retain known charges and unknown reservations.
HTTP 402 durably stops new campaign reservations; latched route circuits and
controller locks prevent silent retries or overlapping physical experiments.

Liquid uses `liquid/d1.1` through OpenRouter's decisions API, pinned to Liquid,
one request per eligible report, at most $0.005 reserved per request. Review
only report content and bounded cited transcript excerpts, never truth. Include
all three compatibility journals in its cumulative allocation. Preserve failed
validation receipts; skip missing reports explicitly. Publish actual model ID,
probabilities, evidence coverage and reported cost. Probability concentration is
not calibrated confidence or measured diagnostic accuracy.

## Execution

Use a clean committed worktree, the existing cloud SUT images and Compose file,
and the existing environment key. Do not rebuild the SUT during the run.

```bash
PYTHONPATH=bench:agent python scripts/run_reference_campaign.py \
  --execute --source /workspace/prod-pager/runs/m4-release100-p2-20261111 \
  --selection runtime/mimo20-selection.json \
  --price-snapshot runtime/provider-prices-20261114.json \
  --out runs/mimo20-reference-20261114
```

Price snapshot SHA-256:
`77c4899f6e1c40bc4e8b15bec64800fefcd00ebd9e50968310e4c8a8bf68cbec`.
The archived snapshot's actual hash is checked and recorded by the controller;
the selection file also records source artifact hashes.

## Reporting and limits

Report every planned physical attempt and condition, including missed detection,
invalid setup, missing reports, provider errors, deadlines and budget stops.
Score reports with the existing offline deterministic scorer; do not substitute
Liquid judgments for truth. Compare the selected historical GLM and new MiMo
rows by specification and seed, clearly labeled **noncontemporaneous matched
replays**, not the same live observation. One observation per fault family,
one host and changing provider/system conditions do not support a broad model
ranking. Do not fill missing outcomes with retries or claim the original
100-attempt benchmark is complete. Retain raw receipts and source identity with
the final report.
