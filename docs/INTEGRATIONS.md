# Coding-agent integrations

Pager can provide a coding agent with a report and its cited evidence so the
agent can investigate a proposed repair. The useful division of work is:

1. Read the incident report and cited evidence.
2. Explain what the evidence supports and what remains uncertain.
3. Propose a small patch and identify the files it would change.
4. Run relevant local checks and report their actual output.
5. Leave approval and deployment to the operator.

This is a workflow for Codex, Claude Code or a CI coding agent using the
available repository artifacts. Pager does not currently ship a standard MCP
server or a live Slack, PagerDuty or CI webhook integration. After
`scripts/bootstrap.sh`, use `.venv/bin/pager` from the source checkout; the
lab assets and run artifacts are not provided by an installed wheel alone.

## Read-only report workflow

Inspect an investigation report and obtain machine-readable output for an
agent:

```bash
.venv/bin/pager report \
  runs/<run>/incidents/<incident>/agent --json
```

The command emits the validated report and recorded run metadata. The adjacent
`transcript.jsonl` contains tool outputs for checking evidence IDs. A useful
coding-agent task prompt is:

```text
Read this Pager report and transcript. Verify every cited evidence ID in the
transcript. Summarize the strongest supported cause, evidence against it, and
unknowns. If the repository contains a relevant code path, propose a minimal
patch and the checks that would validate it. Do not edit deployment state,
approve a rollback, or claim a check passed unless you ran it and captured its
output. Keep the proposed code change separate from any operator decision.
```

Report and transcript paths vary by run. Local artifacts are under `runs/`
(ignored by git); inspect the specific run manifest and report before sharing
them. Do not expose benchmark ground truth to the investigator or coding agent
during a scored investigation. The scorer may use it only after the run is
complete.

## Optional advisory review

The investigator gathers telemetry and operational context, tests hypotheses,
and writes a cited report. The separate OpenRouter Liquid D1.1 step is a
typed-choice second opinion on that report's cited evidence. It cannot replace
the investigator, approve remediation or alter the source report. The operator
reviews the evidence and any proposed action last.

Create an offline request bundle without a provider call. The unified CLI
defaults to offline mode; `--json` emits result metadata for an agent:

```bash
.venv/bin/pager review \
  --agent-dir runs/<run>/incidents/<incident>/agent \
  --out runtime/decision-review-offline --json
```

To make a live request, use a fresh output path and explicitly opt in:

```bash
.venv/bin/pager review \
  --agent-dir runs/<run>/incidents/<incident>/agent \
  --out runtime/decision-review-live --live --max-cost-usd 0.005 --json
```

The request pins `liquid/d1.1` to provider `Liquid` without fallback. E15
records three compatibility calls on a historical report: two responses were
retained as validation failures, and the third returned canonical model
`liquid/d1.1-20261027`, choice `supported`, and six cited evidence items, at
least one excerpted. That single choice is not an accuracy or calibration
result. The three calls reported $0.00010968 total; the successful response
reported $0.00003656 for 1,828 input tokens and zero output tokens. The
advertised price at observation was $0.02 per million input tokens and $0
output tokens. The client uses a conditional $0.005 local reservation; this is
not an invoice guarantee. See [E15](EVIDENCE.md#e15-liquid-decision-check-and-mimo-tool-compatibility-2026-11-14).
Live use is paid and requires `OPENROUTER_API_KEY`.

For the completed study, Liquid reviewed the ten available reports from the
historical GLM tool-agent cases; the ten missing reports were skipped without
a request. All ten returned `supported`, six reports matched both primary
service and mechanism, and four met the scorer's strict completion-gated
outcome. Two reports with matching fields exhausted their budgets. This is not
a false-positive rate or an accuracy measure because Liquid does not receive
benchmark truth. No Liquid calls were made on the new MiMo cohort. See the
[study report](MIMO20_REPORT.md).

## Investigation and benchmark entry points

`pager investigate` defaults to OpenRouter GLM-5.3-flash, with fallback confined
to Morph, Relace and Darkbloom. Supply an alert JSON file, a fresh output path
and an incident ID; use `pager investigate --help` for the complete options.
Explicit backend/model/provider options support separately labeled experiments.

`pager benchmark` alone shows help. The 20-specification reference is complete;
see the [study report](MIMO20_REPORT.md) and [E16](EVIDENCE.md#e16-twenty-fault-reference-and-shadow-decision-study-2026-11-14)
for its results and artifacts. Do not rerun it as a coding-agent task. A new
paid benchmark requires both `--execute` and an explicit profile; this is not
a normal report-inspection command. The explicit selector form is:

```bash
.venv/bin/pager benchmark --execute --profile reference20 -- \
  --source runs/m4-release100-p2-20261111 \
  --selection runtime/mimo20-selection.json \
  --price-snapshot runtime/provider-prices-20261114.json \
  --out runs/mimo20-reference-new
```

That profile needs a source checkout and the frozen selection/source artifacts
described in [the protocol](MIMO20_PROTOCOL.md); the completed run is already
archived. The explicit `legacy` profile retains historical benchmark
reproduction, including its original model choices; it is not the current
reference profile. The investigator currently defaults to GLM-5.3-flash with
Morph, Relace and Darkbloom as allowed fallback routes.

The other unified commands delegate to existing tools: `pager investigate`
can call paid models, while `pager benchmark` and `pager ops` can change the
local lab. They are not read-only report viewers. Use each delegated command's
`--help` before operating it; do not route these commands through an
unreviewed coding-agent action loop.

## CI agent pattern

A CI coding agent can use the same report-first prompt when a job has been given
an archived report and transcript. Keep review and deployment stages separate:

| Stage | Agent task | Operator control |
|---|---|---|
| Investigation | Summarize cited evidence and uncertainties | Review report and citations |
| Patch proposal | Suggest a code change and focused checks | Review diff and check output |
| Validation | Run isolated unit or integration checks | Decide whether results are sufficient |
| Deployment or rollback | No automatic Pager action | Separate authorized release process |

This repository's GitHub workflows run repository checks and a manually
dispatched paid provider smoke. They do not wire Pager reports into an
automated remediation or coding-agent deployment loop. Do not add secrets to
report bundles, logs or prompts.

## Recorded operator and follow-up outcomes

The M5 local demo used a valid cited `budget_exhausted` report after explicit
acknowledgment by an **automated demo operator**. The intentional executor
crash was reconciled to `executed`, duplicate execution was rejected, and the
lab health gate passed after 170.19 seconds. This is not a human approval or a
completed-investigation success. See [M5 demo](M5_DEMO.md) and [E17](EVIDENCE.md#e17-guarded-rollback-and-crash-recovery-2026-11-14).

The subsequent targeted finalization-reserve pilot detected and reverted both
faults, but all four investigations ended at the deadline without reports.
The 60-second reserve did not demonstrate improved completion. See
[FINALIZATION_REPORT.md](FINALIZATION_REPORT.md) and [E18](EVIDENCE.md#e18-finalization-reserve-pilot-2026-11-14).
