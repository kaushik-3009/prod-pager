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
| M4 scorer, baseline, and ablation | Tools implemented; historical P2 is funding-stopped/incomplete in E14; reduced 20-specification reference and review study completed in E16 |
| M5 operator-reviewed rollback | E17 automated local rollback and crash-reconciliation demo completed; investigation was budget-exhausted and explicitly acknowledged by an automated demo operator |
| M6 improvement loop | E18 two-fault reserve pilot completed with no report completion; broader improvement/promotion criteria remain unmet, further study is backlog |

The [release completion ledger](RELEASE_STATUS.md) has the current detailed
acceptance state. Keep these limitations visible:

- The completed [MIMO20 study](MIMO20_REPORT.md) follows
  [MIMO20_PROTOCOL.md](MIMO20_PROTOCOL.md): one selected physical specification
  per portable fault family, three MiMo conditions, and existing GLM rows for
  a noncontemporaneous comparison. It ran from clean commit `1b75219`. Lab
  alerting detected all 20 injected incidents. Each tool-agent condition had 0/20 valid reports;
  single prompt had 3/20 valid, 1/20 strict and 3/20 remediation-correct
  outcomes. This reduced follow-up is complete; the old 100-attempt P2 remains
  an archived, incomplete historical cohort, not the active scope.
- MiMo's ledger records 281 parsed responses costing $0.148494375216 and 51
  unknown reservations totaling $0.561; all conditions are terminal, and no
  402 stop occurred. Providers were Darkbloom (240 responses) and Xiaomi (41);
  none used DeepInfra. Across MiMo and Liquid, new paid work stays under the
  $2 protocol allocation. Keep measured charges distinct from unknown
  reservations; they are not an invoice total.
- E16 records ten Liquid reviews of available historical GLM reports: all ten
  returned `supported`; six matched both primary service and mechanism, and
  four met strict completion-gated scoring. Ten missing reports were skipped.
  This is not a false-positive or accuracy measure. E15's three compatibility
  calls remain retained; E16's ten reviews add $0.00044878, for $0.00055846
  across both batches. No Liquid calls were made for the MiMo cohort.
- The completed MiMo run plus E15/E16 Liquid reviews report $0.148494375216 in
  parsed MiMo charges and $0.00055846 in Liquid charges, plus $0.561 unknown
  MiMo reservations. Do not report the parsed values as account billing or
  treat unknown reservations as free.

- The original full M4 profile was 20 portable faults × 5 repetitions = 100 physical
  incidents across six conditions = 600 planned condition records. Six
  condition records attached to one injected incident are paired observations,
  not six independent faults. This is narrower than the older DESIGN §9 plan of
  25+ faults × 4 seeds per configuration; report the revised scope explicitly.
  The six exclusions and their exact reasons are listed in ADR-0016.
- P2 stopped before the planned 100 physical attempts. Its outcomes, provider
  failures, funding limitation and safe continuation boundary are recorded in
  the [M4 interim report](M4_REPORT.md) and [E14](EVIDENCE.md#e14-two-observer-campaign-checkpoint-funding-stop-2026-11-11).
  This 100-attempt historical P2 target remains incomplete, but is not the
  active gate for the reduced MIMO20 follow-up, which is complete in E16.
- E17 demonstrates a local rollback and crash-reconciliation flow, but not a
  completed investigator or human-approval success. The public site contains
  no approval, deployment, or remediation controls.
- The public portfolio is deployed at [prod-pager.vercel.app](https://prod-pager.vercel.app)
  using Vercel CLI 65.16.0. E19 records the anonymous HTTPS and artifact checks.
  Earlier GitHub Pages permission failures remain historical evidence. Source
  visibility is unchanged; only the curated static website is public.
- PR #1 merged into `main` as `20317b9`. Vercel configuration, CLI instructions
  and `make site-vercel` are on `main` at `f1b7aa1`; CI and the static build passed
  there. Integration passed at `88bc805`; deployment configuration changes no
  lab runtime code. Paid provider checks remain manual.
- The product workspace was released at `b0f9926`: incident inbox search/filters,
  replay controls, citation inspection, report/decision tabs and Markdown/JSON
  exports. All seven records and 65 public HTML routes passed browser checks;
  E19 retains the exact source and artifact scope. CLI help, product guides,
  documentation skin and the 10-page product deck were updated together.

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

At this historical checkpoint, the next items were the local operator demo and
M6. Their current status is in the dated follow-up below.
At that historical checkpoint, GitHub Pages and repository creation had
returned 403; the source repository was private. Current hosting status is
recorded above and in the release ledger. Do not publish the cloud environment.

The portfolio is a static prerecorded bundle, not a live incident console.
The public portfolio is served on Vercel; the source repository remains private.
Retain the source-access limitation and do not publish the cloud environment.

## Current follow-up — 2026-11-14

E15 and E16 record the completed decision compatibility and shadow-review
checks. Across three compatibility calls, two responses failed validation and
the third returned canonical `liquid/d1.1-20261027`, `supported`, six cited
items with partial evidence, and reported $0.00003656. The ten-report GLM
review batch returned `supported` ten times; six reports matched both primary
service and mechanism, four met strict completion-gated scoring and ten
reports were missing and skipped. Together the batches reported $0.00055846.
No Liquid judgments replaced offline truth scores, and no calls reviewed MiMo
outputs. The successful decision and these small samples are not accuracy or
calibration results.

The [MIMO20 study](MIMO20_REPORT.md) completed from clean commit `1b75219`:
lab alerts on all 20 injected physical incidents, 60 MiMo condition observations, with 20
tool-agent deadlines and zero valid reports in each tool-agent condition. The
single-prompt condition had three valid reports, one strict RCA match and three
correct remediations; failures and deadlines are retained. The ledger records
281 parsed responses ($0.148494375216) and 51 unknown reservations ($0.561),
with no 402 stop or active request. The three conditions used Darkbloom 240
times and Xiaomi 41 times, with no DeepInfra responses. Matched specifications
and seeds are distinct physical replays; these data do not establish broad
provider rankings or production performance. The original P2 100-attempt
cohort remains archived and incomplete; the reduced 20-case follow-up is
complete and does not silently repair P2.

M5's three-attempt local demo is complete under E17. The 64 KiB attempt failed
on request size and the first 96 KiB attempt hit its deadline; both remain
retained. The third attempt produced a valid cited `budget_exhausted` report,
which an **automated demo operator** explicitly acknowledged. The proposal's
service, mechanism and action fields matched the injected fault, but strict
completion-gated scores remain false. After rollback, the child intentionally
exited with code 77; the parent reconciled the action to `executed`, rejected
duplicate execution and passed the health gate after 170.19 seconds. This is a
local automated demo, not human approval, production recovery or a strict
investigation success. See [M5 demo](M5_DEMO.md) and [E17](EVIDENCE.md#e17-guarded-rollback-and-crash-recovery-2026-11-14).

The completed [E18 finalization pilot](FINALIZATION_REPORT.md) used two
targeted faults and four MiMo conditions (zero- and 60-second finalization
reserve). Alerts detected both injections and the runner reverted them. All four investigations
hit the 120-second deadline with no report; the reserve markers appeared in
both intervention conditions, but subsequent requests were interrupted. The
pilot showed no completion improvement. Its 23 measured responses cost
$0.010829647224 and four unknown reservations total $0.044; nothing remains
pending. The broader M6 improvement/promotion criteria are unmet and retained
as backlog; there is no active study waiting to run.
