# Pager portfolio summary

Pager is a read-only incident-investigation agent paired with a fault-injectable microservice lab and a benchmark that scores evidence-linked reports after each run. The investigator can inspect metrics, logs, traces and operational history, but it does not receive benchmark ground truth. A separate local operator process gates any lab rollback proposal behind explicit approval.

The workflow is agentic investigation first: gather telemetry and change
context, test hypotheses, and produce a cited report. An optional Liquid D1.1
typed-choice review is a separate second opinion about whether the cited
evidence supports that report. In E15, one historical report received a
`supported` decision from canonical model `liquid/d1.1-20261027`; the evidence
was marked partial, and two earlier compatibility responses failed validation.
This is a compatibility result, not a diagnostic accuracy claim. The operator
reviews evidence and any proposed action last. See [E15](EVIDENCE.md#e15-liquid-decision-check-and-mimo-tool-compatibility-2026-11-14).

The repository implements seven services, 14 read-only investigation tools and 26 injectable faults across 24 mechanisms. These counts describe code, not operational performance; see the [repository component overview](../README.md), [fault catalogue](DESIGN.md) and [M2 evidence](EVIDENCE.md).

## Resume bullets

- Built a reproducible incident-investigation lab with seven Go services, observability and 26 reversible fault scenarios; preserved ground truth outside the read-only investigator.
- Implemented 14 evidence-gathering tools and a report pipeline that validates schema and citations separately from strict root-cause and remediation scoring.
- Added durable request journaling, cached recovery, shared deadlines, cancellation and cost reservations; unknown provider attempts remain explicit rather than being treated as free.
- Designed paired M4 evaluation across six investigation conditions. The two-observer cohort retained 77 injected physical attempts and 444 paired observer invocations before funding stopped; the planned 100 physical incidents are not complete ([M4 report](M4_REPORT.md), [E14](EVIDENCE.md#e14-two-observer-campaign-checkpoint-funding-stop-2026-11-11)).
- Built a separate local approval boundary for rollback proposals, with evidence and deployment-state binding. The E17 automated demo reconciled an intentional executor crash, rejected a duplicate, and passed the recovery gate after 170.19 seconds; the accepted investigation was `budget_exhausted` and required explicit automated-operator acknowledgment, so it is not a strict agent success or human approval.
- Implemented a typed OpenRouter Decisions API review for cited reports. In E16, all ten available historical GLM reports received `supported`; six matched both primary service and mechanism, and four met strict completion-gated scoring. Ten reports were missing and skipped. This is not a false-positive or accuracy result ([E15/E16](EVIDENCE.md#e16-twenty-fault-reference-and-shadow-decision-study-2026-11-14)).

## Current limits

The original full M4 plan covered 20 portable faults × five repetitions, or 100 planned physical incidents, with six conditions per detected case. Its historical P2 stopped at 77 injected attempts: 74 detected, three undetected, one additional pre-injection cancellation and 22 unrun. Its 444 observed invocations do not complete that 100-attempt plan. P2 is archived evidence, not the active scope of the reduced 20-case follow-up described above. See the [protocol](M4_PROTOCOL.md), [pilot evidence](EVIDENCE.md#e13-serial-and-paired-process-engineering-pilots-2026-11-11), [aborted six-observer cohort](EVIDENCE.md#e13a-aborted-six-observer-scale-cohort-and-provider-recheck), and [funding-stop report](M4_REPORT.md).

The E17 local fault-to-approval-to-rollback demo completed with the limits above. The source repository is private. The current GitHub integration returned HTTP 403 for Pages configuration and repository creation; account owner/admin action is needed to configure access. No public hosting URL is claimed. The static portfolio package is built and browser-checked locally; see [release status](RELEASE_STATUS.md).

The completed [MIMO20 study](MIMO20_REPORT.md) replays one selected incident
per portable fault family, reuses 60 historical GLM condition rows, and
records 60 new MiMo outcomes. Lab alerting detected all 20 injected incidents. The
tool-agent and no-runbook conditions each had 0/20 valid reports; single prompt
had 3/20 valid, 1/20 strict root-cause matches and 3/20 exact remediations.
The ledger has $0.148494375216 parsed MiMo response charges and 51 unknown
reservations totaling $0.561; no 402 stop occurred. This selected lab study
does not establish general model accuracy or a broad ranking. Its historical
GLM comparisons used matching specifications and seeds on different live
faults.

The shadow Liquid review used ten available historical GLM reports; all ten
returned `supported`, while six matched both primary service and mechanism and
four achieved strict completion-gated scoring. Ten missing reports were
skipped. This is not a false-positive rate: Liquid saw cited report evidence,
not ground truth. No Liquid calls were made on MiMo outputs. Full detail and
limitations are in [E16](EVIDENCE.md#e16-twenty-fault-reference-and-shadow-decision-study-2026-11-14).
The previous 100-attempt P2 campaign remains archived and incomplete, rather
than the active scope of this reduced follow-up.

The M6 finalization-reserve pilot selected two faults, with baseline and
60-second-reserve MiMo conditions for each. Lab alerts detected both injections
and the runner reverted them; all four investigations timed out without reports. The reserve
marker appeared in the two intervention runs, but the following request was
interrupted. No completion improvement was demonstrated. See
[FINALIZATION_REPORT.md](FINALIZATION_REPORT.md) and [E18](EVIDENCE.md#e18-finalization-reserve-pilot-2026-11-14).
The targeted measurement is closed. Broader M6 promotion criteria remain
unmet as backlog; there is no active study pending.
