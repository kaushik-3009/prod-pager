# Release evaluation protocol

This prospective protocol separates the release evaluation from the small M3
sample and the two engineering pilots. Read ADR-0016 for the fault exclusions
and the change from the original 25+ fault scope. This is a synthetic lab
experiment, not a production accuracy or provider ranking study.

## Planned experiment

Twenty portable faults, five independently seeded repetitions each, produce
100 planned physical attempts. Every detected incident is observed by six
conditions: GLM-5.3-flash through Morph and Claude Haiku 5.5 through Anthropic,
each with tool agent, fixed single-prompt baseline, and tool agent without
runbooks. There are 600 planned condition records, paired by physical incident.
Invalid injections, detection misses, unavailable providers, invalid reports,
deadlines and crashes remain visible; they do not become successful diagnoses.
No failed physical attempt is silently reinjected.

The formal run uses six concurrent read-only observers on one active fault.
Physical fault injection remains serial. Concurrency reduces the observation
window difference between conditions, but shared control-plane load, response
times and temporal observations can still differ. Rotation determines process
startup order. A successful two-observer pilot establishes the process path,
not identical timing or six-observer performance. Each formal record includes
its actual timing and concurrency.

From the configured cloud checkout:

```bash
export PAGER_COMPOSE_FILE="$PWD/runtime/cloud-base.json"
make bench BENCH_ARGS='--faults portable --reps 5 --seed 20261111 --budget-usd 10 --max-llm-calls 30 --deadline-s 120 --parallel-conditions 6 --out runs/m4-release100-20261111'
```

Follow CLOUD.md for trusted tools, caches, proxy exclusions and credentials.
The command uses live paid requests. The global reservation limit is $10;
unknown charges retain their reservation. Per-request assumptions are $0.01
for GLM and $0.015 for Haiku, based on advertised prices and the bounded local
request envelope. They are conditional local controls, not assured invoice
limits. Output is capped at 4096 tokens, serialized local requests at 64 KiB,
and each condition at 30 total calls and 120 seconds. The parent watchdog adds
at most a documented 30-second startup/teardown grace before terminating a
stuck worker. Provider circuits latch after three consecutive 429 responses;
no hidden client retries or automatic condition repairs are enabled.

## Analysis rules

Persist source SHA, dirty state, fault parameters, seeds, load/noise, prompt and
schema hashes, actual model/provider metadata and every observed failure. Truth
stays outside the investigator; scoring occurs after artifacts are captured.
The baseline collects a bounded, fixed generic evidence bundle and makes one
request using the same report validator. Its available evidence and interaction
strategy differ deliberately; a baseline failure is not repaired with extra
calls. No-runbook observations differ only in runbook availability.

Report injection validity/detection separately from report validity, strict and
alternative-service RCA, service-only match, remediation match and harmful
proposals. Budget exhaustion is incorrect. Keep failures in the appropriate
attempt denominator; do not count six conditions as six independent faults.
Report coverage for latency/call/token/cost distributions and billing
uncertainty. Wilson intervals are conditional on the independent-incident
assumption within each condition; repeated fault families, one host and one
model snapshot limit interpretation. Model differences require a paired
analysis, not subtraction of independent confidence intervals.

Pilots are separate cohorts with different seeds/concurrency/source scopes.
Any improvement changes are made after this run, with a separate source/hash
and a labeled matched follow-up. No alert threshold or benchmark truth is tuned
to improve results. An aborted run retains planned-but-unrun cases and the exact
stop reason; it does not establish the 100-attempt exit.

## Amendment A — lower observer concurrency (2026-11-11, before the new cohort)

The six-observer cohort at clean source `a000398` was explicitly stopped after
its first detected physical incident produced three Morph HTTP 429 failures.
All six condition outcomes are retained, together with a second physical attempt
cancelled before injection and 98 unrun cases. Its scorecard records
`abort_reason: cancelled`; this was an operator decision, not a hidden automatic
retry or a completed 100-case experiment. The provider message identifies
upstream rate limiting without establishing its cause. Concurrency is a
plausible contributor, not a proven diagnosis. The original prospective protocol
and cohort are retained above and in the source history.

A new, separately labeled cohort uses **two** concurrent observers; all other
experiment settings, fault plans and model conditions remain unchanged. The
same deterministic seeds support case matching, but failed observations in the
first cohort are never replaced or pooled away. The two-observer engineering
pilot establishes that this process path ran; it does not promise rate-limit
immunity. The new run must retain any further provider failures and stop reasons.
After stopping, fresh one-request tool checks succeeded for Morph and Relace;
Darkbloom returned HTTP 429. Smoke checks are not diagnosis results.

```bash
export PYTHONUNBUFFERED=1
make bench BENCH_ARGS='--faults portable --reps 5 --seed 20261111 --budget-usd 10 --max-llm-calls 30 --deadline-s 120 --parallel-conditions 2 --out runs/m4-release100-p2-20261111'
```

Do not describe results from this revised cohort as the original six-observer
protocol. Report both cohorts and this adaptation, including the possibility
that upstream conditions changed between them.
