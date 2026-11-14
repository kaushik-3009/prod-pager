# Product overview

## The problem

An alert is a symptom with a clock attached. During an incident, the on-call
engineer still has to connect that symptom to recent changes, service health,
traces, logs, dependencies and the relevant runbook. Context is spread across
tools, and a confident explanation is not useful unless someone can check why
the system reached it.

Pager is a research prototype for that first-pass investigation. It gathers
read-only evidence from a small observable service system and writes an
incident report with hypotheses, evidence references, unknowns and a proposed
remediation. The benchmark injects faults with known causes and scores the
report offline. This makes the system inspectable and lets the project study
where investigation succeeds or fails.

## What an operator gets

- **A cited account of the incident.** Reports link claims to tool results in
  the recorded transcript; citations are checked against the evidence IDs.
- **A compact view across signals.** Metrics, logs, traces, deploy and feature
  flag history, dependency state and alert-specific runbooks are available to
  the investigator.
- **An explicit second opinion.** The optional Liquid D1.1 decision layer sends
  the report and cited evidence through OpenRouter's typed choice interface.
  It returns either `supported` or `needs_more_investigation`. This is advisory
  evidence about the decision, not a new report or approval.
- **A separate operator boundary.** `pagerops` builds a rollback proposal
  bound to report evidence and the exact local deployment state. The operator
  reviews and records the decision; the investigator has no write tools.

One live D1.1 compatibility check is recorded in [E15](EVIDENCE.md#e15-liquid-decision-check-and-mimo-tool-compatibility-2026-11-14).
For a historical `notifications-timeout-config` report, the canonical model
`liquid/d1.1-20261027` returned `supported` with six cited items; at least one
was excerpted and the review marked its evidence partial. Three compatibility
calls together reported $0.00010968, including two retained validation
failures. This is not a diagnostic accuracy, reliability or calibration
measurement.

In the completed study, Liquid reviewed the 10 available reports from the
selected historical GLM tool-agent cases; 10 other cases had no report and
were skipped without a call. All ten reviews returned `supported`; six reports
matched both primary service and mechanism, and four passed the scorer's
strict completion-gated outcome. This does not measure a false-positive rate:
the decision receives bounded cited evidence, not benchmark truth. No Liquid
reviews were made on the new MiMo reports.

## Concrete lab scenarios

The [M3 report](M3_REPORT.md) retains selected historical investigations:

- **Feature flag regression:** the `flag-new-pricing` fault pages on elevated
  orders errors. A retained Morph report correctly identified the
  `orders / feature_flag` cause, but exhausted its investigation budget.
- **Queue consumer stall:** `queue-poison-message` pages on a stuck worker
  queue. The retained report named the worker service but selected
  `consumer_stalled` instead of the injected `poison_message` mechanism.
- **Dependency TLS failure:** `provider-cert-expired` creates a dependency
  certificate failure. Historical results include provider failures; do not
  read them as a general provider or model comparison.

These examples are recorded synthetic incidents, not customer stories. The
full retained M4 checkpoint covers a separate, larger evaluation and remains
incomplete; see [M4 interim report](M4_REPORT.md) and [E14](EVIDENCE.md#e14-two-observer-campaign-checkpoint-funding-stop-2026-11-11).

## Decision and action boundaries

```text
signals and runbook → investigator report → optional advisory review
                                               │
                                  operator checks evidence and state
                                               │
                                  separate local action boundary
```

The investigator observes and proposes. It cannot execute remediation. The
Liquid review cannot approve remediation or mutate investigation results. The
operator tool is a distinct local application with its own journal and guarded
executor. One automated local demo intentionally crashed the executor after
rollback, then reconciled the journal to `executed`, rejected a duplicate, and
passed the health gate after 170.19 seconds. The accepted report was
`budget_exhausted`; an **automated demo operator** explicitly acknowledged it.
This is not a human approval or a completed-investigation success. The tool is
not production authentication, a hosted control plane or an integration with a
live paging service. See [M5 demo](M5_DEMO.md) and [E17](EVIDENCE.md#e17-guarded-rollback-and-crash-recovery-2026-11-14).

## Current scope

Pager is a research and portfolio lab, not production SRE software. The target
is a static prerecorded portfolio demo backed by a fault-injectable local
system. The public site is not claimed to be hosted. The active protocol
selects one specification from each of 20 portable fault families for a
three-condition MiMo reference cohort, using historical GLM observations for
a noncontemporaneous matched comparison. No new GLM or Haiku calls are part of
that campaign. Lab alerting detected all 20 injected incidents, and the study
recorded 60 MiMo condition outcomes. Tool-agent and no-runbook runs had no
valid reports (0/20 each); the single-prompt condition had 3/20 valid reports,
1/20 strict root-cause match and 3/20 remediations. See the [study report](MIMO20_REPORT.md)
and [E16](EVIDENCE.md#e16-twenty-fault-reference-and-shadow-decision-study-2026-11-14)
for failures, cost coverage and protocol context. These observations are from
one selected case per fault family on one host; they do not support a broad
model ranking or production performance claim. The earlier 100-attempt P2
cohort remains an archived, incomplete historical run ([M4 report](M4_REPORT.md)),
not the active follow-up scope.

The targeted M6 finalization-reserve pilot tested two reserve settings on two
faults. Lab alerting detected both injections, but all four MiMo
investigations exceeded the 120-second deadline without reports. The 60-second
reserve marker appeared in both intervention runs, but their subsequent
requests were interrupted. The pilot did not demonstrate a completion
improvement; parsed response costs were $0.010829647224 and four unknown
reservations totaled $0.044. See [finalization report](FINALIZATION_REPORT.md)
for the paired records and limits. The broader M6 improvement exit and
promotion criteria remain unmet; further work is backlog, not an active study.

Pager does not claim production diagnostic accuracy, real-world MTTR, customer
adoption, autonomous remediation, or live integrations with Slack, PagerDuty,
MCP or cloud monitoring services.
