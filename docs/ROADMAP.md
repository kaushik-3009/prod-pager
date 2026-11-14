# Roadmap

This roadmap separates implemented foundations from planned product work. A
planned item is not evidence that an integration or measurement already runs.

## Current foundations

- **Implemented:** fault-injectable microservice lab, observability, SLO alerts,
  fault runner and offline scorer.
- **Implemented:** read-only investigation, replayable transcripts, cited
  reports, fixed single-prompt baseline and no-runbook condition.
- **Implemented:** local operator proposal, approval journal, review page and
  guarded rollback executor. The end-to-end recovery demo is pending.
- **Implemented, not live-validated:** Liquid D1.1 typed-choice advisory request
  using OpenRouter's alpha Decisions API. No live result is recorded.
- **Retained but incomplete:** prior M4 cohort and outcomes. The 100-attempt
  completion gate remains open; see [M4 interim report](M4_REPORT.md).

## Priorities

### 1. Finish the small MiMo reference and close the accounting loop

The active [MIMO20 protocol](MIMO20_PROTOCOL.md) selects **20 carefully
selected specifications, one per portable fault**, for a new MiMo reference
cohort in three conditions: tool agent, single prompt and no runbooks. The run
is in progress; no cohort outcomes are claimed yet. It reuses the existing GLM
outputs for a noncontemporaneous matched comparison and makes no new GLM or
Haiku calls. Prior Haiku/Inkling/Jev results remain historical records.
Record actual charges, failures and every planned condition before drawing a
comparison. The earlier 100-attempt continuation estimate is historical, not
the active scope.

The global new paid-call cap is **$2**. The prospective allocations are $1.50
for MiMo, $0.25 for Liquid D1.1 review and $0.25 as buffer. These are spending
limits for the planned work, not measured costs or provider-enforced billing
ceilings. The benchmark is in progress; no cohort outcomes are claimed here.
Record actual amounts from its run ledger. See the active
[protocol](MIMO20_PROTOCOL.md) and [E15](EVIDENCE.md#e15-liquid-decision-check-and-mimo-tool-compatibility-2026-11-14);
the older [continuation proposal](CONTINUATION_PLAN.md) is retained for history.

### 2. Validate the decision layer against known cases

The E15 compatibility example exists; next, capture a bounded, separately
labeled shadow-review cohort and compare each choice with the cited report's
evidence and the offline benchmark outcome.
Measure missing/conflicting evidence and abstention (`needs_more_investigation`)
as first-class outcomes. Do not let a review change a historical report or its
score. Keep cost and unknown request outcomes in the ledger. Add calibration
only after there is a complete, reviewed sample.

### 3. Diff reports across changes

Build an offline report-diff view for paired incident runs. Show which cited
signals, hypotheses, unknowns and proposed actions changed, with links to both
transcripts. This helps an operator inspect whether a prompt, tool or model
change improved the explanation without hiding regressions in other fields.

### 4. Add a read-only MCP bridge

Expose report lookup and cited transcript evidence as read-only resources for
coding agents. Keep fault ground truth and scorer data outside that interface.
Require explicit run selection and preserve the source artifact hashes. Pager
does not currently provide an MCP server; the coding-agent workflow in
[Integrations](INTEGRATIONS.md) uses repository artifacts directly.

### 5. Import operator snapshots

Add an explicit local import for sanitized metrics, logs, traces and deploy
history snapshots so an operator can investigate a saved incident without
connecting the investigator to live production systems. Preserve timestamps,
source labels and provenance; reject malformed or oversized bundles. This is a
future feature, not a current live monitoring integration.

### 6. Consider read-only Slack ingestion

If a real need emerges, evaluate an opt-in importer for alert context and
thread text. Treat messages as untrusted evidence, redact secrets, retain
provenance and require user-selected channels and time windows. This is planned
and not implemented; Pager has no Slack integration today.

## Out of scope

Autonomous remediation, production credentials, write-capable coding agents,
hosted incident control planes and claims about real-world MTTR are outside the
current project. Any future action integration must preserve the separation
between investigation, operator approval and execution.
