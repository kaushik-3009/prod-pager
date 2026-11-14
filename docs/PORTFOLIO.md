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
- Built a separate local approval boundary for rollback proposals, with evidence and deployment-state binding. A live operator recovery demonstration remains pending.
- Implemented a typed OpenRouter Decisions API review for cited reports; recorded one `supported` response with partial evidence, while retaining two validation failures. This is a single compatibility example, not a model accuracy result ([E15](EVIDENCE.md#e15-liquid-decision-check-and-mimo-tool-compatibility-2026-11-14)).

## Current limits

The M4 plan covers 20 portable faults × five repetitions, or 100 planned physical incidents. Six conditions per case produce 600 planned paired records, not 600 independent faults. P2 stopped at 77 injected attempts: 74 detected, three undetected, one additional pre-injection cancellation, and 22 unrun. Its 444 observed invocations do not complete the planned 100-attempt exit or support general accuracy or provider-ranking claims. See the [protocol](M4_PROTOCOL.md), [pilot evidence](EVIDENCE.md#e13-serial-and-paired-process-engineering-pilots-2026-11-11), [aborted six-observer cohort](EVIDENCE.md#e13a-aborted-six-observer-scale-cohort-and-provider-recheck), and [funding-stop report](M4_REPORT.md).

The local operator workflow has not yet completed its live fault-to-approval-to-rollback recovery demonstration. The source repository is private, GitHub Pages and repository-creation access were unavailable during release validation, and no public hosting URL is claimed. The static portfolio package is built and browser-checked locally; see [release status](RELEASE_STATUS.md).

The active follow-up is the [MIMO20 protocol](MIMO20_PROTOCOL.md): one
preselected incident per portable fault family, three MiMo conditions, and
existing GLM observations for a noncontemporaneous matched comparison. The run
is underway; no 20-case outcome is claimed yet. Its $2 spending allocation is
$1.50 MiMo, $0.25 Liquid reviews and $0.25 buffer. The prior 100-attempt P2
campaign remains funding-stopped and incomplete; the smaller cohort does not
complete that M4 exit.
