<div align="center">

<img src="site/favicon.svg" alt="Pager" width="72" height="72">

# Pager

### Investigate incidents with the evidence in view.

Pager brings incident signals, investigation reports and their cited evidence into one workspace. Explore a replay in your browser, open the interactive workspace offline, or run a new investigation against the local lab.

[Live site](https://prod-pager.vercel.app) · [Open the workspace](https://prod-pager.vercel.app/workspace.html) · [Download](https://prod-pager.vercel.app/#download) · [Product overview](docs/PRODUCT.md) · [Roadmap](docs/ROADMAP.md)

[![CI](https://github.com/kaushik-3009/prod-pager/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/kaushik-3009/prod-pager/actions/workflows/ci.yml?query=branch%3Amain) [![Desktop builds](https://github.com/kaushik-3009/prod-pager/actions/workflows/desktop.yml/badge.svg)](https://github.com/kaushik-3009/prod-pager/actions/workflows/desktop.yml) [![MIT License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) [![Go 1.27.4](https://img.shields.io/badge/Go-1.27.4-00ADD8?logo=go)](sut/go.mod) [![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python)](pyproject.toml) [![Release 0.2.0](https://img.shields.io/badge/release-0.2.0-6B5CE7)](CHANGELOG.md)

</div>

## Explore Pager

Pager makes it easier to follow an incident from its first alert to the evidence behind a proposed explanation. The workspace brings together an incident inbox, replayable event sequence, report, evidence citations and optional decision review.

Use the [hosted workspace](https://prod-pager.vercel.app/workspace.html) to explore seven recorded cases. Search and filter the inbox, replay evidence, switch between investigation, report and decision views, inspect citations, and export a record as Markdown or JSON. Download the [offline workspace](https://prod-pager.vercel.app/#download) to open the same interactive experience locally.

Pager also includes a command-line investigation workflow for a seven-service observability lab. It gathers metrics, logs, traces, service state, deployment and feature-flag history, database activity and runbooks, then writes a structured report with evidence references. A separate operator tool supports explicit review of local rollback proposals.

## Get Pager

Choose the workspace that fits how you want to explore:

| Package | Download | Open it |
|---|---|---|
| Windows x64 | [Pager-Windows-x64.zip](https://prod-pager.vercel.app/downloads/Pager-Windows-x64.zip) | Extract and launch Pager.exe |
| macOS Apple Silicon | [Pager-macOS-AppleSilicon.zip](https://prod-pager.vercel.app/downloads/Pager-macOS-AppleSilicon.zip) | Extract and launch Pager.app |
| macOS Intel | [Pager-macOS-Intel.zip](https://prod-pager.vercel.app/downloads/Pager-macOS-Intel.zip) | Extract and launch Pager.app |
| Linux x64 | [Pager-Linux-x64.tar.gz](https://prod-pager.vercel.app/downloads/Pager-Linux-x64.tar.gz) | Extract and launch Pager |
| Offline browser workspace | [Pager-Workspace.html](https://prod-pager.vercel.app/downloads/Pager-Workspace.html) | Double-click the HTML file |

The desktop launchers open the interactive workspace in your default browser and cache the workspace for offline use. The standalone HTML file opens directly in a browser and includes the recorded workspace data.

## How an investigation flows

```mermaid
flowchart LR
    A[Alert and service signals] --> B[Read-only investigator]
    B --> C[Metrics, logs, traces, changes and runbooks]
    C --> D[Report with evidence citations]
    D --> E[Replay and inspect in Pager workspace]
    D --> F[Optional typed decision review]
    E --> G[Operator reviews proposed action]
    G --> H[Separate local approval and guarded operation]
```

The investigator reads the available service context and records hypotheses, unknowns, cited evidence and a proposed remediation. The optional Liquid D1.1 review returns a typed `supported` or `needs_more_investigation` decision. The distinct `pagerops` workflow binds an operator decision to a report and local deployment state.

## What you can do

- **Explore a recorded incident:** filter the inbox, replay its timeline and open cited evidence alongside the report.
- **Compare report views:** inspect the investigation, findings and optional decision check in dedicated tabs.
- **Export your review:** download a selected record as Markdown or JSON.
- **Investigate a new lab alert:** run the CLI against synthetic services and observability data, then inspect and score its report offline.
- **Review an operation separately:** prepare a local rollback proposal linked to the report and deployment state for an explicit operator decision.

The product overview explains the audience and workflows. The [integrations guide](docs/INTEGRATIONS.md) covers using reports with a coding agent. The [roadmap](docs/ROADMAP.md) describes upcoming functionality.

<details>
<summary>Repository development: run the local investigation lab</summary>

For repository setup and package development, see the [getting started guide](docs/GETTING_STARTED.md). The local investigation lab uses Python 3.12+, Go 1.27.4, `uv` 0.13.5 and Docker Compose. From a repository checkout:

```bash
scripts/bootstrap.sh
make up
make smoke
make faults
make detect FAULTS=db-missing-index REPS=1
make down
```

To run a new model-backed investigation, configure a provider key such as `OPENROUTER_API_KEY`, then use `.venv/bin/pager investigate --help` for alert and run options. Model requests can incur provider charges. Report inspection, replay and scoring are available as local workflows; see the [integrations guide](docs/INTEGRATIONS.md) for examples.

For checks that use saved fixtures and do not need a live provider:

```bash
make test-agent
make test-unit
make lint
make typecheck
```

</details>

## Source and project details

Pager is MIT licensed. The repository includes the interactive workspace, local service environment, investigator, offline scorer, operator workflow, runbooks and retained technical reports. The reference studies and supporting evidence are collected under [`docs/`](docs/).

For setup and contribution guidance, see [CONTRIBUTING.md](CONTRIBUTING.md). Product and evaluation detail is available in the [evidence ledger](docs/EVIDENCE.md), [MIMO20 study](docs/MIMO20_REPORT.md) and [release status](docs/RELEASE_STATUS.md).
