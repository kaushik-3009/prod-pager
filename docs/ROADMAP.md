# Roadmap

This roadmap separates implemented foundations from planned product work. A
planned item is not evidence that an integration or measurement already runs.

## Current foundations

- **Implemented:** fault-injectable microservice lab, observability, SLO alerts,
  fault runner and offline scorer.
- **Implemented:** read-only investigation, replayable transcripts, cited
  reports, fixed single-prompt baseline and no-runbook condition.
- **Implemented:** local operator proposal, approval journal, review page and
  guarded rollback executor. E17 records an automated local crash-recovery demo;
  its investigator was `budget_exhausted`, so it is not a completed-agent or
  human-approval success.
- **Implemented and live-checked:** Liquid D1.1 typed-choice review. The
  [20-fault study report](MIMO20_REPORT.md) records ten GLM report reviews and
  their limits; this is not a calibrated decision model.
- **Completed reference study:** 20 selected physical incidents and 60 MiMo
  condition outcomes, reported in [MIMO20_REPORT.md](MIMO20_REPORT.md). The
  historic 100-attempt P2 campaign remains funding-stopped in [M4_REPORT.md](M4_REPORT.md);
  it is retained context, not the active follow-up gate.
- **Completed targeted finalization pilot:** E18 tested 0- and 60-second
  reserves on two faults. All four investigations hit the deadline without
  reports; the pilot showed no completion improvement. Broader M6 promotion
  criteria remain unmet, and further evaluation is backlog, not an active run.

## Priorities

### 1. Review what the completed studies support

The finalization pilot is a measured negative result, not an open campaign.
Review the failure traces and define a bounded hypothesis before proposing any
new experiment. No study or model call is currently pending. Avoid treating
the small samples as broad accuracy, ranking, calibration or improvement
claims.

### 2. Extend decision review carefully

The completed sample returned `supported` for all ten available historical
GLM reports, but four did not meet strict scoring; ten missing reports were
skipped. This does not establish false positives, accuracy or calibration.
Future work should test evidence sufficiency and abstention separately, without
letting Liquid change reports or acting as the truth scorer.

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
