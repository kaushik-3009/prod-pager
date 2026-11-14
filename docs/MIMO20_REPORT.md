# Twenty-fault investigation and decision study

Status: **live reference run in progress**. This page is the follow-up report,
not a completion claim for the historical 100-attempt campaign.

## What the study measures

Pager's agent chooses read-only tools, tests hypotheses against telemetry and
operational history, and writes a cited incident report. Compare that workflow
with a fixed single-prompt evidence bundle and an agent without runbooks.
Liquid D1.1 separately reviews the report's cited evidence through a typed
decision interface. It never receives fault truth or authorizes an action.

The [prospective protocol](MIMO20_PROTOCOL.md) fixes 20 specifications, one per
portable fault family, before new outcomes. Reuse 60 historical GLM condition
rows and run 60 new MiMo conditions across 20 physical replays. Matched specs
and seeds do not make the two cohorts contemporaneous observations. The
original funding-stop results remain in [the M4 report](M4_REPORT.md).

## Status and accounting

The new reference controller launched from clean commit
`1b75219b48802d5bd0638b45d900024d0277e633`. It uses the existing cloud SUT
images and original Compose bind mounts. A recorded runtime wiring receipt
aligns the clean worktree's certificate path with the mounted lab certificate
directory before any certificate fault. The source code remains unchanged.

The $2 allocation covers $1.50 for MiMo, $0.25 cumulative Liquid reviews and a
$0.25 compatibility buffer. Charges and unknown reservations are reported
separately. All planned conditions, missed detections, failed reports, provider
errors and deadlines will remain in the final results.

## Reading the scores

Schema/citation validity, diagnostic-field match and strict root-cause success
are separate outcomes. The existing strict score requires the investigator to
finish with `complete` status as well as a valid report and matching primary
service and mechanism. A correct report written at budget exhaustion therefore
does not earn strict success. Remediation success has the same completion gate.

A Liquid `supported` result means that the submitted report appeared supported
by its bounded cited excerpts. It is neither a truth score nor calibrated
confidence. Review coverage excludes missing reports explicitly; probabilities
are retained with the evidence supplied and any truncation.

## Completed historical GLM shadow review

The selected historical tool-agent cohort contains 10 reports and 10 missing
reports. Liquid reviewed the 10 available reports and returned `supported` for
all of them. Primary service matched in nine, mechanism in seven, and both
fields in six. Four earned strict success; two reports with matching fields
had exhausted their investigation budget. The 10 reviews reported $0.00044878,
or $0.00055846 including the three compatibility calls. See
[E16](EVIDENCE.md#e16-twenty-fault-reference-and-shadow-decision-study-2026-11-14).

The four field mismatches deserve a closer reading. Three reports used broader
mechanism labels: `config_regression` instead of `rate_limit_misconfig`, and
`code_regression` instead of `consumer_stalled` or `conn_pool_exhaustion`.
For example, the gateway report described `RATE_LIMIT_RPS=8` under about 20 rps
of traffic, but selected the broader configuration label. The fourth report
named `postgres` for a database lock that affected `inventory`; the scorer
accepts that component as an alternative, while strict scoring requires the
primary service. These are differences in completion and answer granularity,
not evidence of six incorrect narratives or a measured Liquid false-positive
rate. The decision model's bounded evidence review complements the explicit
benchmark contract; it does not enforce that contract or replace truth scoring.

## Reproduce the analysis

After the controller finishes, analyze saved artifacts offline:

```bash
PYTHONPATH=bench:agent python scripts/analyze_reference.py \
  --old runs/m4-release100-p2-20261111 \
  --new runs/mimo20-reference-20261114 \
  --selection runtime/mimo20-selection.json \
  --decision-batch runs/liquid-glm20-20261114 \
  --out runtime/mimo20-comparison.json
```

The final evidence entry will retain the exact command, source identity,
hardware, raw artifacts and actual spending. One observation per fault family,
one host and provider availability limit the conclusions to this lab study.
