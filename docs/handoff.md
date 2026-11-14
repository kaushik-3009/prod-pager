# Handoff

Updated 2026-11-14. Start with this file, then read `AGENTS.md`,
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
| M4 scorer, baseline, and ablation | Tools implemented; historical pilots are in E13; P2 funding-stopped at a partial checkpoint in E14; original 100-attempt exit pending; separate 20-specification MiMo reference in progress |
| M5 operator-reviewed rollback | Proposal, local approval interface, journal and guarded executor implemented; end-to-end fault-to-recovery demonstration is pending |
| M6 improvement loop | Pending after a measured evaluation and separately labeled follow-up |

The [release completion ledger](RELEASE_STATUS.md) has the current detailed
acceptance state. Keep these limitations visible:

- The active reference is governed by [MIMO20_PROTOCOL.md](MIMO20_PROTOCOL.md),
  which supersedes the earlier prospective 100-attempt continuation estimate
  for this follow-up. It selects one specification from each of 20 portable
  fault families and runs three MiMo conditions, reusing historical GLM
  observations for a noncontemporaneous matched comparison. The campaign was
  launched from clean commit `1b75219`; it is in progress and has no final
  cohort outcomes yet. It does not complete the original M4 100-attempt exit.
- New paid calls share a $2 allocation: $1.50 MiMo, $0.25 cumulative Liquid
  reviews and $0.25 buffer. MiMo's per-request reservation, $0.33 per-case
  reservation, hard $1.50 campaign cap, one attempt per call, HTTP 402 stop,
  and physical-run lock are defined in the active protocol. These are
  conditional local limits, not an invoice guarantee. Do not launch extra
  calls or retry failures; preserve unknown charges and the stop snapshot.
- E15 records one successful Liquid D1.1 advisory response on a historical
  report after two retained validation failures. It returned `supported` with
  six cited items and partial evidence; this is compatibility evidence, not
  accuracy or calibration. The three calls reported $0.00010968 total.

- The current M4 profile is 20 portable faults × 5 repetitions = 100 physical
  incidents across six conditions = 600 planned condition records. Six
  condition records attached to one injected incident are paired observations,
  not six independent faults. This is narrower than the older DESIGN §9 plan of
  25+ faults × 4 seeds per configuration; report the revised scope explicitly.
  The six exclusions and their exact reasons are listed in ADR-0016.
- P2 stopped before the planned 100 physical attempts. Its outcomes, provider
  failures, funding limitation and safe continuation boundary are recorded in
  the [M4 interim report](M4_REPORT.md) and [E14](EVIDENCE.md#e14-two-observer-campaign-checkpoint-funding-stop-2026-11-11).
  The M4 completion gate remains pending.
- The live M5 rollback recovery flow has not been demonstrated. The public site
  contains no approval, deployment, or remediation controls.
- GitHub Pages and repository creation returned 403 in the release setup. The
  bundle is locally buildable and its deployment workflow exists, but no public
  URL or TLS-hosted portfolio is claimed.
- GitHub CI, including security, and integration passed at `abf5859`. Newer
  changes require fresh checks. P2 launched from clean source `49debac`; paid
  provider checks remain manual.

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

## Historical M4 pilot: exact recorded outcomes

The archived run is `runs/m4-pilot-20261111/`, retained in
[E13](EVIDENCE.md#e13-serial-and-paired-process-engineering-pilots-2026-11-11). Its
campaign manifest records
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

The scorecard records four strict RCA matches and three correct remediations
out of the six attempted conditions;
failed/deadline outcomes are scored as incorrect. With one shared physical
incident, these counts do not support statistical comparisons. The artifacts
are archived in E13. Leave E11 unchanged.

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

`make bench` and `pager benchmark` show profile help by default. Live execution
requires both `--execute` and an explicit profile. The current `reference20`
profile runs the frozen matched MiMo study described in
[MIMO20_PROTOCOL.md](MIMO20_PROTOCOL.md); see [Integrations](INTEGRATIONS.md)
for its command. The explicit `legacy` profile preserves older campaign
reproduction and its original model choices. Use a fresh output path and keep
every failure. Offline rescoring uses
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

## Historical continuation checkpoint — 2026-11-11

E13/E13a archive the earlier pilots and the explicitly aborted six-observer
scale cohort. Read those entries and Amendment A in `M4_PROTOCOL.md` before
interpreting their results. The aborted cohort retains one injected case, one
attempt cancelled before injection, and 98 unrun cases; preserve that record.
E12a records the static image patch and mobile clipping fix.

P2 stopped after five HTTP 402 responses in case 076 because provider account
credits were unavailable. The campaign's local $10 reservation had headroom;
account billing totals and key identifiers are not part of the release record.
The snapshot retains 77 injected attempts, 74 detected and three undetected
`db-connection-hog` faults, one index 077 attempt cancelled before injection,
and 22 unrun cases. Five case-076 HTTP 402 responses and two Anthropic HTTP 429
responses in case 052 remain recorded; their causes are not generalized. The
74 detected incidents produced 444 observed invocations across six paired
conditions. This is not a completed 100-attempt evaluation. See the
[interim report](M4_REPORT.md) and [E14](EVIDENCE.md#e14-two-observer-campaign-checkpoint-funding-stop-2026-11-11).

That historical continuation remained funding-stopped; do not mutate or
overwrite its snapshot. Its earlier proposed resume is superseded for new work
by the separately identified 2026-11-14 reference protocol below.

Next, complete any permitted continuation and review its failure taxonomy.
Then run and document the automated local operator recovery demo
(`scripts/demo_rollback.py`, `M5_DEMO.md`); do not describe it as a human
approval click. M5's actual demo and M6's matched follow-up remain pending.
GitHub Pages and repository creation still return 403; the source repository
is private. Do not publish the cloud environment.

The portfolio is a static prerecorded bundle, not a live incident console.
Public hosting remains unverified, and the source repository is private; retain
the source-access limitation and do not publish the cloud environment.

## Current follow-up — 2026-11-14

E15 documents a Liquid D1.1 decision check and a separate MiMo tool-call
compatibility smoke. The D1.1 check used the existing `notifications-timeout-config`
GLM tool-agent report. Two response-validation failures are preserved; the
third response came from canonical `liquid/d1.1-20261027`, returned
`supported`, included six cited items with partial evidence, and reported
$0.00003656. The three calls reported $0.00010968 total. This is one advisory
compatibility example, not a diagnostic accuracy result. No remediation was
executed.

The active [MIMO20 protocol](MIMO20_PROTOCOL.md) fixes a selected incident for
each portable fault family and three MiMo conditions, with historical GLM rows
reused for matched analysis. It launched from clean commit `1b75219`. The run is
still in progress; don't publish cohort outcomes until every planned record,
charge and stop condition is reviewed. The protocol's explicit execution flag,
campaign cap, pre-request reservation, one-attempt policy, durable HTTP 402
stop and serial physical-run lock are required. Do not start parallel campaign
work or issue retries. Keep $2 cumulative new spend within the allocations
listed above; the limits depend on provider-reported prices and do not promise
an invoice ceiling.
