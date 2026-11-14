# Pager

**An alert says something is wrong. Pager assembles what changed, what the
telemetry says, and which explanation the evidence supports.** It turns a noisy
page into a cited incident report an on-call engineer can inspect before
deciding what to do.

Pager is a research lab and a portfolio project, not a production incident
service. Its local microservice shop generates realistic failures; its
read-only investigator searches telemetry, deployment history and runbooks;
and its benchmark scores reports against known causes after each investigation.
The investigator cannot change the system. A separate local operator tool can
prepare and journal a guarded rollback proposal for human review.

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

## What the evaluation says

Pager's evidence distinguishes three questions: did the alert detect the
fault, did the investigator produce a valid cited report, and did its diagnosis
and proposed action match the benchmark truth? Scores are offline and do not
turn synthetic faults into claims about production accuracy.

The retained M4 checkpoint is incomplete: 77 physical attempts were
injected, 74 detected, and six paired conditions produced 444 invocations. The
planned 100-attempt exit was not completed; P2 is archived historical evidence,
not the active reduced follow-up scope. Those results do not establish a
general accuracy rate or model ranking. See the [interim report](docs/M4_REPORT.md),
[evidence ledger](docs/EVIDENCE.md), and [release status](docs/RELEASE_STATUS.md).

The lab alerting detected all 20 injected incidents in the completed 20-fault
reference study, which produced 60 MiMo condition records. Both tool-agent conditions had 0/20 valid
reports; the single-prompt condition had 3/20 valid reports and 1/20 strict
root-cause matches. The MiMo ledger records $0.148494375216 parsed charges and
51 unknown reservations totaling $0.561. These are study outcomes, not a
general accuracy claim. See the [study report](docs/MIMO20_REPORT.md) and
[E16](docs/EVIDENCE.md#e16-twenty-fault-reference-and-shadow-decision-study-2026-11-14).
The available historical GLM rows were reused for a noncontemporaneous matched
comparison; they were not fresh GLM investigations.
The original 100-attempt P2 cohort remains archived and incomplete; its
failures and funding stop are preserved in the [M4 report](docs/M4_REPORT.md).

The targeted M6 finalization pilot tested zero-second and 60-second final
report reserves on two faults. Lab alerting detected both injections and the
runner reverted them, but all four MiMo investigations reached their 120-second deadline
without a report. The reserve marker appeared in both intervention runs, but
the follow-on request was interrupted; no completion improvement was
demonstrated. Parsed responses cost $0.010829647224 and four unknown
reservations total $0.044. See [FINALIZATION_REPORT.md](docs/FINALIZATION_REPORT.md).

## Repository map

| Path | Purpose |
|---|---|
| `sut/`, `deploy/`, `loadgen/` | Local services, Compose stack, telemetry and load |
| `bench/pagerbench/` | Fault catalogue, incident runner and offline scorer |
| `agent/pageragent/` | Read-only investigator, replay, baseline and advisory decision layer |
| `agent/pagerops/` | Separate local operator approval and guarded rollback tool |
| `runbooks/` | Generic guidance keyed to alert type |
| `site/` | Static portfolio demo with prerecorded, sanitized data |
| `docs/`, `evidence/` | Design, protocols, reports, decisions and retained evidence |

Read [Product overview](docs/PRODUCT.md) for the problem and boundaries,
[Integrations](docs/INTEGRATIONS.md) for a coding-agent workflow, and the
[Roadmap](docs/ROADMAP.md) for prioritized next steps. Contribution setup is
in [CONTRIBUTING.md](CONTRIBUTING.md).
