# Handoff

Updated 2026-11-11. Start with this file, then read `AGENTS.md`,
`docs/DESIGN.md`, `docs/EVIDENCE.md`, and the [release completion ledger](RELEASE_STATUS.md).
E11 and the original [M3 report](M3_REPORT.md) preserve the 2026-11-10
investigation results; do not rewrite them to reflect later code changes.

## What Pager is

Pager is a research and portfolio lab: a fault-injectable microservice system,
a read-only incident investigator, offline scoring and baselines, and a separate
local operator tool for reviewing possible rollbacks. It is not a production
SRE service, and the agent cannot execute remediation. The intended public
surface is the static, prerecorded portfolio demo.

## Current status

| Milestone | State |
|---|---|
| M1 system under test, observability, SLO alerts | Done; E1–E6 |
| M2 fault library, runner, detection measurement | Done; E7–E10 |
| M3 read-only investigation report and replay | Narrow exit met; E11 remains the historical live-model record |
| M4 scorer, baseline, and ablation | Tools implemented; a one-fault serial pilot is recorded locally; the 100-case evaluation is pending |
| M5 operator-reviewed rollback | Proposal, local approval interface, journal and guarded executor implemented; end-to-end fault-to-recovery demonstration is pending |
| M6 improvement loop | Pending after a measured evaluation and separately labeled follow-up |

The [release completion ledger](RELEASE_STATUS.md) has the current detailed
acceptance state. Keep these limitations visible:

- The current M4 profile is 20 portable faults × 5 repetitions = 100 physical
  incidents across six conditions = 600 planned condition records. Six
  condition records attached to one injected incident are paired observations,
  not six independent faults. This is narrower than the older DESIGN §9 plan of
  25+ faults × 4 seeds per configuration; report the revised scope explicitly.
  The six exclusions and their exact reasons are listed in ADR-0016.
- The two-observer live pilot is running against the TLS certificate fault. It
  detected the page at 32 seconds and the two investigators are still running.
  Keep completion pending until both results and their artifacts are reviewed.
  Do not inject physical faults concurrently.
- The live M5 rollback recovery flow has not been demonstrated. The public site
  contains no approval, deployment, or remediation controls.
- GitHub Pages and repository creation returned 403 in the release setup. The
  bundle is locally buildable and its deployment workflow exists, but no public
  URL or TLS-hosted portfolio is claimed.
- The recorded GitHub CI, including security, and integration workflows passed
  at PR head `cdb69ec`; receipts are in [E12](EVIDENCE.md#e12-release-guardrails-reproducibility-and-security-checks-2026-11-11).
  A later local integration run passed after reset using the base Alpine 3.24
  image built from `b7dfd20`-equivalent code. These results do not replace fresh
  receipts for a later release commit. Paid provider checks remain manual.

## Implemented investigation guardrails

The current implementation has materially changed since E11. Its code and tests
now provide:

- A hard total model-call cap that includes finalization. The M3 fixture with 31
  calls against a 30-call setting remains historical evidence of the old graph.
- A whole-investigation deadline and cancellation propagation. Canceled campaign
  workers are stopped and completed condition outcomes are retained. The
  campaign worker watchdog, latched provider circuits and nested-deadline fixes
  passed the 120-test run recorded in E12.
- A committed request journal and cached responses for recovery. Unknown request
  attempts fail closed, and resumed runs must keep the original run identity.
- A maximum local serialized request size, completion-token limits, per-request
  and total spend reservations, partial-charge retention, and per-provider
  circuits. Cost bounds depend on advertised prices and a bounded local request
  envelope; provider billing is not independently guaranteed. Never present a
  reservation as an invoice ceiling.
- Deterministic offline scoring for report schema, citation validity, strict and
  alternative service match, mechanism, remediation correctness, and harmful
  actions. Crashes, invalid citations and exhausted deadlines remain failures;
  unattempted or invalid incidents do not inflate agent denominators.
- A single-prompt baseline with a fixed evidence bundle, one request, the same
  schema/citation checks, and immutable resume behavior. The no-runbook condition
  keeps resource limits fixed while changing the tool condition.

The M3 outcome and cost caveats remain exactly as recorded in E11. The new
controls do not retroactively change that evidence.

## M4 pilot: exact recorded outcomes

The local run is `runs/m4-pilot-20261111/`. Its campaign manifest records
commit `e98875a38e99456521cc58c4d618cfffd231c7b0` with a dirty working tree,
started `2026-11-11T07:44:52Z`, Linux x86_64, one `flag-new-pricing` physical
incident, campaign seed 73, physical seed 1201798311, high load at 28 rps,
20-second hold, and 360-second detection timeout. A 120-second investigation
deadline and a $1 campaign budget were configured. The six conditions ran
serially against the same fault. Their order was rotated, but observations
change over time; this is a pilot, not an accuracy benchmark or a provider
ranking.

| Condition | Agent outcome | Strict RCA / remediation | Agent elapsed | Tool calls | Parsed response cost (USD) |
|---|---|---|---:|---:|---:|
| GLM tool agent | Complete; cited report valid | Correct / correct | 107.3 s | 23 | 0.00568436220 |
| GLM single prompt | Complete; cited report valid | Correct / incorrect remediation | 55.6 s | 9 | 0.00051050439 |
| GLM without runbooks | `deadline_exceeded`; no report | Incorrect / no report | 120.0 s | 26 | 0.00510843564 observed; billing uncertain |
| Claude tool agent | Complete; cited report valid | Correct / correct | 43.5 s | 24 | 0.01603572300 |
| Claude single prompt | Failed citation validation; no report | Incorrect / no report | 9.6 s | 9 | 0.00157637700 |
| Claude without runbooks | Complete; cited report valid | Correct / correct | 43.9 s | 22 | 0.01441053900 |

All six conditions saw the same detected incident with 68.1-second detection
latency. In the Claude single-prompt transcript, narrative sentences were put
in `evidence_refs`; the citation validator rejected them because they were not
evidence IDs. The GLM no-runbook run reached its 120-second deadline. Its
scorecard retains measured successful-response costs but marks billing
uncertain. Other costs are sums of parsed successful-response usage, not
confirmed invoice totals. Do not sum them into a billed-cost claim.

The scorecard (`runs/m4-pilot-20261111/scorecard.json`) records four strict RCA
matches and three correct remediations out of the six attempted conditions;
failed/deadline outcomes are scored as incorrect. With one shared physical
incident, these counts do not support statistical comparisons. The artifacts
are currently in git-ignored `runs/`, not a committed EVIDENCE entry. Promote a
sanitized manifest, scorecard and failure analysis into `evidence/` and add a
new evidence entry before using this pilot as an external claim. Leave E11
unchanged.

## Operator boundary (M5)

`pagerops` is a distinct local operator tool, not an investigator tool. Its
proposal builder checks the source report and transcript citations, records
hashes of the report/transcript/run, and binds the proposal to the exact current
and previous deployment/configuration. The local executor checks the Docker
context, Compose project, deployment ledger and target container before it can
roll back the local lab.

The approval journal and HMAC key require private user-owned files and record
the OS identity. Stale, changed, expired or already-decided approvals are
rejected; ambiguous writes require explicit operator reconciliation against
observed lab state. Execution is dry-run by default. `--execute` is an explicit
opt-in for approved local lab writes. The loopback approval page and its token
are a local single-user boundary, not production authentication or a remotely
hosted control plane. No live rollback/recovery demo has been run for release.
See [ADR-0016](ADR/0016-guarded-campaign-and-operator-boundary.md).

## Commands

Use the frozen environment for repeatable setup:

```bash
scripts/bootstrap.sh                 # uv sync --frozen --extra dev
make test-unit                       # Go, Python and Prometheus rule checks
make lint                            # golangci-lint, Ruff and config validation
make typecheck                       # go vet and mypy --strict
make test-integration                # requires the local stack
make score RUNS='runs/a runs/b'      # offline; no model calls
make site                            # build and validate dist/site; no model calls
```

The default `make bench` campaign makes paid provider calls for up to 100
physical incidents and six conditions, with a default $10 campaign reservation.
It is intentionally not a routine check. Obtain the run budget and machine
availability before invoking it. For a small explicitly approved pilot, the
CLI supports `pagerbench bench --faults flag-new-pricing --reps 1 --out runs/m4-small-pilot`;
choose a fresh output path, and keep every failure. Offline rescoring uses
`pagerbench score <run-dir> --out <new-scorecard.json>`; existing artifacts are
never overwritten.

For the local approval interface, `pagerops serve --port 8766` binds to
127.0.0.1. Review a proposal before deciding; the separate `serve --execute`
flag enables approved lab writes. Do not point this tool at remote Docker
contexts, arbitrary Compose files, or production services.

CI details are in `.github/workflows/ci.yml`, `integration.yml`,
`live-smoke.yml`, and `pages.yml`. The live smoke workflow requires manual
selection of one provider and makes one paid request. Pages builds `dist/site`;
building the bundle locally does not publish it.

## Repository map

```text
sut/         Go microservices and role implementations
deploy/      Compose, observability, database seed, and local site container
bench/       Fault catalog, runner, campaign, deterministic scorer
agent/       Read-only investigator, request journal, baseline, pagerops
runbooks/    Generic per-alert guidance; keep fault-specific hints out
scripts/     Setup, provider smoke/audit and static-site build
site/        Static portfolio and sanitized prerecorded incident data
docs/        Design, evidence, reports, release status, ADRs and handoff
evidence/    Committed evidence only; promote validated pilot artifacts here
runs/        Local run artifacts; git-ignored
```

## Hard constraints and known limitations

- Keep agent tools read-only and benchmark ground truth inaccessible during
  investigation (DESIGN I1/I3). Evaluate against truth only after a run.
- Preserve valid, undetected, invalid, crashed and unrun incidents. Do not rerun
  or overwrite a failed attempt to make a result look clean.
- Keep alerts and fault calibration separate (ADR-0011); change fault severity
  or system configuration rather than tuning page thresholds.
- The host-sensitive fault exclusions and six E11-era provider outcomes are
  listed in the evidence log. Do not infer general diagnostic accuracy,
  provider reliability, cost billing, or remediation quality from the small
  samples here.
- Live provider checks are paid. Credentials stay in secret-managed environment
  variables; never write them to `.env`, logs, evidence or run artifacts.
- The lab is sized for an 8 GB laptop. Keep container memory limits, Grafana
  opt-in, avoid simultaneous long jobs, and `make down` after lab work.
- Several detections depend on host calibration. In particular, E7 records the
  `db-connection-hog` misses and E10 notes Postgres reached 40/45 connections.
  Use `docs/EVIDENCE.md` for exact context and limitations.

## Next work, in order

1. Retain E12's CI, security and Alpine 3.24 integration receipts. Recheck the
   exact release commit before claiming its gates are green; keep the paid
   provider smoke separately labeled.
2. Promote the 2026-11-11 pilot artifacts into committed, sanitized evidence;
   document exact commands, hardware/runtime, cost uncertainty and failure
   outcomes without modifying E11.
3. Wait for the running two-observer TLS pilot to finish, then review and retain
   both condition results, timings and request ledgers. Do not overlap physical
   fault injection.
4. Run the predeclared 100-case profile only after the evidence, budget, host and
   CI gates are ready. Record exclusions, order and cancellation outcomes.
5. After M4 evaluation, categorize measured failure modes and run targeted
   improvements as a separately labeled matched follow-up (M6).
6. Record a complete local approval/recovery demonstration for M5. Public
   hosting remains blocked until account access permits Pages/repository
   configuration; do not claim a live public URL in the meantime.

## Active continuation — 2026-11-11 08:38 UTC

The E13 pilots and the explicitly aborted six-observer scale cohort are now
committed. Read E13/E13a and M4_PROTOCOL.md Amendment A before interpreting any
scale results. The original cohort retains one injected case, one attempt
cancelled before injection and 98 unrun cases; do not replace those outcomes.
The static image patch and actual mobile clipping fix are recorded in E12a.
The recorded evaluation UI, BLOG.md and PORTFOLIO.md are pushed through
`56e0003`. CI and integration passed at `49debac`; later commits have their own
check status. Public hosting remains unverified and source visibility unchanged.

A separately labeled 100-attempt cohort is **actively running**:
`runs/m4-release100-p2-20261111`, log `/tmp/pager-m4-release100-p2.log`.
It started at clean `49debac`, uses the original 100 deterministic specs and six
conditions in waves of two, and has a $10 reservation ceiling, 30 total calls
and 120-second condition deadline. The first physical case completed without
429s but retained wrong diagnoses, deadlines, invalid citations and exhaustion.
That is one case, not a completed benchmark. The parent process is PID 700922
and the exec polling session is 49285 in this chat. Verify process identity
before any signal; do not start another physical fault, reset or stack shutdown
while this run is active. No inference/fault/SUT source edits are authorized as
part of the ongoing measurement; writing/static packaging can proceed.

Next work remains: finish and archive this cohort with every planned row,
write its actual report and failure taxonomy, then run the explicit automated
operator recovery demo (`scripts/demo_rollback.py`, M5_DEMO.md). The demo must
not be presented as an actual human click. Only after baseline evaluation is
finished should measured failure categories drive M6 changes and a separately
labeled matched follow-up. The new `scripts/compare_scorecards.py` performs
purely offline paired analysis with exploratory fault-ID cluster intervals;
it does not establish physical equivalence or a completed M6 result.

The actual static server on localhost:8088 is healthy and runs image
`40d065afed415d42e77dd0c12f9df76c57675f41ba7c6c30ea9383dd6328bf22`;
it is the recorded build with pending full results, not a live incident console.
Its same-database Trivy scan had zero HIGH/CRITICAL findings. Do not publish the
cloud environment or change the private source repository's visibility.
