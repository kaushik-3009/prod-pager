# Pager

[Live demo](https://prod-pager.vercel.app) · [Download portfolio](https://prod-pager.vercel.app/pager-workbench.zip) · [Presentation](https://prod-pager.vercel.app/docs/release-checkpoint.pdf)

**An alert says something is wrong. Pager assembles what changed, what the
telemetry says, and which explanation the evidence supports.** It turns a noisy
page into a cited incident report an on-call engineer can inspect before
deciding what to do.

Pager is an incident investigation workspace. Its read-only agent uses 14 tools
to connect alerts with metrics, logs, traces, change history and runbooks, then
builds a report with inspectable evidence citations. An optional decision-model
check provides a second opinion; operators keep control of any action.

## Your investigation, in one workspace

- **Find the incident:** search and filter the inbox, then open a saved case.
- **Follow the work:** replay its evidence sequence and inspect cited sources.
- **Review the finding:** switch between investigation, report and decision views.
- **Take it with you:** export the selected record as Markdown or JSON, or
  download the full workspace for local use.
- **Run a new investigation:** use the CLI against the included seven-service
  environment, with a separate approval workflow for rollback proposals.

The included validation environment can reproduce faults and score reports
after an investigation. Ground truth stays outside the investigator.

The [public incident workspace](https://prod-pager.vercel.app) lets a reader
search and filter recorded cases, replay a timeline, inspect report citations
and export Markdown or JSON. It is a static bundle of prerecorded data; running
a new investigation requires the source checkout and local lab.

## Follow an incident

Start with a feature-flag regression: a changed pricing flag causes the orders
service to return errors. The alert reports the symptom. Pager can gather the
recent flag and deploy history alongside service metrics, traces, logs and the
matching runbook, then produce a report with evidence references for its cause
and remediation proposal. The operator can verify those references and the
deployment state before making any decision.

The repository also models a poison message that stalls a queue consumer, an
expired dependency certificate, and database faults such as a missing index.
These are reproducible lab scenarios, not customer incidents. A small historical
live-model sample is preserved in the [M3 report](docs/M3_REPORT.md): for
example, one queue investigation named the worker service but got the mechanism
wrong. That result illustrates why Pager keeps the cited evidence and scores
the report against the injected cause instead of presenting a plausible story
as a verified diagnosis.

## How Pager makes the decision reviewable

```text
alert + local telemetry + deploy history + runbook
                    │
                    ▼
     read-only investigator → cited report
                    │
          optional separate review
                    ▼
   operator inspects evidence and deployment state
                    │
                    ▼
       separate local approval / rollback tool
```

The main investigator gathers evidence and reports hypotheses, unknowns and a
proposed action. Its cited evidence IDs must exist in the recorded transcript.
An optional Liquid D1.1 review is implemented as a separate typed-choice
decision request: it receives the report and cited evidence and can say that
the cause is supported or that more investigation is needed. One recorded
compatibility check returned `supported` for a historical report, with six
cited evidence items and a partial-evidence marker. This is a single advisory
judgment, not a diagnostic accuracy or calibration result. See [E15](docs/EVIDENCE.md#e15-liquid-decision-check-and-mimo-tool-compatibility-2026-11-14).
It cannot rewrite the report, approve a change or execute remediation.
In the larger study, Liquid reviewed ten available historical GLM reports:
all ten returned `supported`, six matched service and mechanism, and four met
strict scoring. Ten missing reports were skipped. Liquid did not review the
MiMo cases; this sample does not establish false-positive rate or accuracy.
See [MIMO20 report](docs/MIMO20_REPORT.md).

The operator boundary is separate by design. `pagerops` can bind a rollback
proposal to the source report, transcript and exact local deployment state;
approval and guarded local execution are explicit operator actions. One local
automated demo reconciled an intentional executor crash, rejected duplicate
execution and passed the health gate after 170.19 seconds. Its investigator
report was valid but `budget_exhausted`; an automated demo operator explicitly
acknowledged that status. This is not a human approval or successful
investigation score. See the [M5 demo record](docs/M5_DEMO.md).

## Try the local lab

Requirements: Python 3.12, Go 1.27.4, `uv` 0.13.5, Docker Compose, and (for
fault injection) a running Docker or OrbStack environment. Run from a checkout:

```bash
scripts/bootstrap.sh
make up
make smoke
make faults
make detect FAULTS=db-missing-index REPS=1
make down
```

`make smoke` exercises the local request path and observability. `make faults`
lists the fault catalogue, including its ground truth; keep that command for
lab setup and scoring, never expose its output to an investigation agent.
`make detect` injects and reverts a fault while measuring whether the alert
fires. The commands above are repo workflows; this project is not distributed
as a self-contained pip install because the Compose stack, Go services,
runbooks and site assets live in the checkout.

For a reproducible offline code workflow, run checks individually:

```bash
make test-agent        # local fixtures and recorded transcripts; no model API
make test-unit         # Go, Python and Prometheus rule tests
make lint
make typecheck
make test-integration  # requires `make up`; follow with `make down`
```

Live model calls use `OPENROUTER_API_KEY` or `ANTHROPIC_API_KEY` from the
environment and may incur charges. The optional shadow decision command and
the current CLI integration are documented in [Integrations](docs/INTEGRATIONS.md).
Do not run a live request as part of routine checks.

After `scripts/bootstrap.sh`, the installed `.venv/bin/pager` command reads a
completed report without a provider call:

```bash
.venv/bin/pager report \
  runs/<run>/incidents/<incident>/agent --json
```

`pager review` also defaults to offline request preparation; `--live` is the
explicit paid decision call. `pager investigate`, `pager benchmark` and
`pager ops` delegate to tools that can call models or change the local lab.

## Validation and reliability

Pager is useful as a hands-on incident investigation workbench: explore how a
synthetic service failure appears in telemetry, inspect a report and its source
evidence, or run the local lab and see how an investigation behaves under
repeatable faults. The hosted workspace uses recorded incident data; running a new
investigation requires the source checkout and local stack.

The completed 20-fault study detected all 20 injected faults, but the two
tool-agent conditions produced no valid reports and the single-prompt baseline
produced 3/20. This is a useful product constraint: Pager makes investigation
artifacts inspectable and failures measurable, but current model runs do not
show a dependable automated diagnosis. The study, historic incomplete cohort,
and targeted follow-up are documented in the [study report](docs/MIMO20_REPORT.md),
[M4 report](docs/M4_REPORT.md), and [finalization report](docs/FINALIZATION_REPORT.md).
Full release state and evidence live in [release status](docs/RELEASE_STATUS.md)
and the [evidence ledger](docs/EVIDENCE.md).

## Repository map

| Path | Purpose |
|---|---|
| `sut/`, `deploy/`, `loadgen/` | Local services, Compose stack, telemetry and load |
| `bench/pagerbench/` | Fault catalogue, incident runner and offline scorer |
| `agent/pageragent/` | Read-only investigator, replay, baseline and advisory decision layer |
| `agent/pagerops/` | Separate local operator approval and guarded rollback tool |
| `runbooks/` | Generic guidance keyed to alert type |
| `site/` | Interactive incident workspace and downloadable product demo |
| `docs/`, `evidence/` | Design, protocols, reports, decisions and retained evidence |

Read [Product overview](docs/PRODUCT.md) for the problem and boundaries,
[Integrations](docs/INTEGRATIONS.md) for a coding-agent workflow, and the
[Roadmap](docs/ROADMAP.md) for prioritized next steps. Contribution setup is
in [CONTRIBUTING.md](CONTRIBUTING.md).
