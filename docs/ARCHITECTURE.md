# How Pager fits together

Pager connects operational signals, investigation agents and human review in
one evidence-driven workflow.

![Pager architecture: incident context, read-only investigation, cited report, workspace, decision review and operator review](../assets/architecture.svg)

## Investigation engine

An alert starts an investigation. The agent uses 14 tools to inspect metrics,
logs, traces, changes, dependencies and runbooks. Reports connect findings to
source evidence and keep unresolved questions alongside the explanation.

## Workspace

The browser and desktop workspace share the same interface: an incident inbox,
evidence replay, citation inspection, report and decision views, and exports.
Desktop packages carry the interface and incident collection in one executable.

## Decision models

Liquid D1.1 provides a typed review of the report and its cited evidence. The
review answers a focused question: support the explanation, or investigate
further. This stage is separate from the investigator's report and the
operator's approval workflow.

## Operator workflow

The operator tool binds a proposal to report evidence and the current deployment
state. Approval, execution and reconciliation are journaled separately.

## Engineering handoff

Markdown exports fit incident notes and reviews; JSON exports support automation.
A coding agent can inspect the cited context and prepare a focused patch for
review. See [coding-agent integrations](INTEGRATIONS.md).
