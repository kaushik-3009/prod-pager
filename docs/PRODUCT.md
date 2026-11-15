# Pager product overview

## Incident investigation, with the evidence in view

Pager gives engineers a workspace for following an alert through the signals and changes that help explain it. Its recorded incident workspace makes each investigation easy to explore: search the inbox, replay the evidence sequence, inspect report citations and export the case for further review.

The product has two ways to work. The browser workspace and desktop downloads provide an interactive replay of seven recorded incidents. The CLI runs new investigations in a local seven-service lab and stores reports with their evidence transcript for review and offline scoring.

## The investigation workspace

Each incident record brings together:

- An inbox with search and report filters.
- An event sequence that can be replayed step by step.
- Investigation, report and decision-check tabs.
- Citation controls for opening recorded evidence details.
- Markdown and JSON export for the selected record.

Open the [hosted incident workspace](https://prod-pager.vercel.app/workspace.html), or get the [desktop and offline browser editions](https://prod-pager.vercel.app/#download). The desktop launcher keeps a copy of the workspace available locally; the single-file HTML edition opens directly in a browser.

## The local investigation workflow

The lab contains seven services, telemetry and reversible fault scenarios. Pager's read-only investigator uses 14 tools to examine metrics, logs, traces, service state, deployment and feature-flag history, database activity and runbooks. It writes a structured report with hypotheses, unknowns, evidence references and a proposed remediation. The offline scorer can validate the saved artifact and compare its claims with the lab's injected cause after the investigation is complete.

An optional Liquid D1.1 decision check returns a typed `supported` or `needs_more_investigation` result over the report and its evidence. It keeps the original report intact. The separate `pagerops` operator workflow can prepare a rollback proposal bound to that report and current local deployment state; an operator records the decision before guarded local execution.

## A typical path

1. Open the [Pager workspace](https://prod-pager.vercel.app/workspace.html) and choose an incident from the inbox.
2. Replay its sequence, inspect citations and move between investigation, report and decision views.
3. Export the record as Markdown or JSON for notes, review or a coding-agent handoff.
4. To investigate a new alert, follow the [getting started guide](GETTING_STARTED.md), run an investigation and inspect its report and transcript.
5. Give the saved report and transcript to a coding agent to check citations, trace the relevant code and propose a focused patch. See [Using Pager with a coding agent](INTEGRATIONS.md).

## Architecture

![Pager architecture](../assets/architecture.svg)

The workspace presents saved records, while the CLI connects to the included local lab to produce a new report. Report generation, advisory review and operator actions remain distinct steps.

## What is next

The next product work focuses on importing a user's incident bundle, retaining saved cases and views between sessions, adding source connectors, and making report review available to coding agents through a decision-review interface. See the [roadmap](ROADMAP.md) for the planned behavior and acceptance criteria.

For report formats and handoff examples, see [Integrations](INTEGRATIONS.md). Technical evaluation context and retained study evidence are available in the [MIMO20 report](MIMO20_REPORT.md) and [evidence ledger](EVIDENCE.md).
