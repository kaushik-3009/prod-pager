# Pager product overview

## Turn an alert into evidence a person can check

When a service pages, the on-call engineer has to connect the symptom to
metrics, logs, traces, recent deployments, feature flags, dependencies and
runbook guidance. Pager is an incident investigation workbench for making that
first pass visible: it gathers operational context and writes a structured
report that links its claims to evidence.

The primary audience is an engineer learning, evaluating or improving
AI-assisted incident investigation. Pager is also useful to platform teams
that want a repeatable lab for examining agent reports and failure modes. It
runs against a synthetic service shop, so every incident can be explored
without connecting the investigator to a production account.

## What Pager provides

- **Incident context in one report.** A read-only investigator has 14 tools
  across metrics, logs, traces, service state, deploy and feature-flag history,
  database activity and runbooks. Its report records hypotheses, evidence
  references, unknowns and a proposed remediation.
- **A concrete environment to investigate.** Seven services run as a local
  microservice shop with observability, alerting and reversible fault
  scenarios. A developer can generate an alert, inspect the evidence path and
  compare a report with the incident record afterward.
- **Reviewable evidence.** Evidence references must point to tool results in
  the transcript. The offline scorer checks report validity, cited evidence,
  root-cause fields and proposed remediation against the injected cause after
  the investigation is saved.
- **A separate optional second opinion.** Liquid D1.1 can return a typed
  `supported` or `needs_more_investigation` decision over a report and cited
  evidence. It does not write the original report or authorize an action.
- **A distinct operator workflow.** The local `pagerops` tool can prepare a
  rollback proposal bound to the report and current local deployment state.
  An operator reviews and records a decision; the investigator itself has no
  write tools.

## A practical workflow

1. Open the [recorded incident workspace](https://prod-pager.vercel.app), search
   or filter the incident inbox, and select a case. Six recorded M3 cases and
   one separate advisory-review record are available.
2. Replay the case timeline, inspect report claims against cited evidence, and
   switch between the report and advisory review. Export report material as
   Markdown or JSON when useful. The workspace uses prerecorded sanitized
   records and makes no live model or service calls.
3. For a hands-on run, use a source checkout and start the local stack. Generate
   a lab alert, run an investigation with an explicitly configured provider,
   then inspect the report and score it offline. The [README quickstart](../README.md#try-the-local-lab)
   has the commands.
4. Give a saved report and transcript to a coding agent to check the citations,
   explain the strongest supported cause and propose a focused code change.
   The agent can suggest checks; an engineer reviews any patch and keeps
   deployment decisions separate. See [Coding-agent workflow](INTEGRATIONS.md).

## Product boundaries

```text
alert and synthetic telemetry → read-only investigation → cited report
                                                  ├── optional typed review
                                                  └── separate operator review
```

Pager ships a hosted incident replay workspace and a CLI for the included local
investigation environment. The hosted workspace uses saved incident data; new
investigations run through the CLI. Slack, PagerDuty and MCP connectors are
listed on the roadmap. The read-only investigator produces a report; actions
require the separate local operator tool, which is not
a hosted control plane or production authentication system.

The completed 20-fault reference study found alerts for all 20 injected cases,
but the tool-agent conditions had no valid reports and the single-prompt
condition had 3/20 valid reports. That result sets a practical expectation:
use Pager to inspect and study investigation workflows, not to rely on an
automated diagnosis. Detailed cohorts, scoring rules and limits are in the
[reference report](MIMO20_REPORT.md), [evidence ledger](EVIDENCE.md), and
[release status](RELEASE_STATUS.md).
