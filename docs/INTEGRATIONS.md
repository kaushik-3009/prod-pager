# Use Pager with a coding agent

A saved Pager investigation gives a coding agent concrete operational context
for a proposed repair: the report, a transcript of the evidence gathered, and
run metadata. The public workspace offers a quick way to explore the saved
reports, replay timelines, inspect citations and export Markdown or JSON. For
source-level work, use the checkout workflow below. A coding agent can then
check whether cited evidence exists, explain what it supports, locate the
relevant code and propose a focused change for an engineer to review.

This is a repository workflow for Codex, Claude Code or another coding agent.
Pager does not currently provide an MCP server, live Slack or PagerDuty
connection, CI webhook, or automatic patch and deployment loop. The incident
lab, reports and source checkout are local artifacts.

## Start with a saved report

After `scripts/bootstrap.sh`, inspect a report with the read-only CLI:

```bash
.venv/bin/pager report \
  runs/<run>/incidents/<incident>/agent --json
```

The investigation directory also contains `transcript.jsonl`. Give the report,
transcript and relevant source checkout to your coding agent with a task such
as:

```text
Investigate this proposed repair using the Pager report and transcript.
1. Check each cited evidence ID against the transcript.
2. Summarize the strongest supported cause, contrary evidence, and unknowns.
3. Find the relevant code path and propose the smallest useful patch.
4. Identify focused checks, then run them and report the actual output.
5. Keep code changes separate from operator approval and deployment decisions.
Do not infer benchmark truth from the report or claim a check passed unless
its command completed successfully.
```

Report paths vary by run. Local run artifacts live under `runs/` and are
ignored by git, so choose the needed incident directory explicitly. During a
scored run, benchmark ground truth stays outside the investigator and coding
agent; the offline scorer uses it only after the report is saved.

## Optional report review

The optional Liquid D1.1 decision step checks whether cited report evidence
supports the report or whether more investigation is needed. It is separate
from the investigation and cannot change its report or approve an action.

Prepare an offline review bundle without a model request:

```bash
.venv/bin/pager review \
  --agent-dir runs/<run>/incidents/<incident>/agent \
  --out runtime/review-offline --json
```

To make one live provider request, explicitly add `--live` and use a new
output directory:

```bash
.venv/bin/pager review \
  --agent-dir runs/<run>/incidents/<incident>/agent \
  --out runtime/review-live --live --max-cost-usd 0.005 --json
```

Live review requires `OPENROUTER_API_KEY` and may incur a charge. The local
cost reservation is conditional and is not an invoice guarantee. E15 records
three compatibility calls on one historical report: two validation failures
and one `supported` decision with six cited items, including partial evidence.
In the E16 batch, ten available historical GLM reports all received
`supported`; six matched both primary service and mechanism and four met
strict completion-gated scoring. Ten reports with no output were skipped.
These results are a small workflow check, not an accuracy, calibration or
false-positive measurement. See [E15/E16](EVIDENCE.md#e15-liquid-decision-check-and-mimo-tool-compatibility-2026-11-14).

## Run a new investigation

A hands-on investigation needs the source checkout, local service stack and
explicit provider credentials. See the [quickstart](../README.md#try-the-local-lab)
and run `.venv/bin/pager investigate --help` for alert input and run options.
The default route is OpenRouter GLM-5.3-flash with configured fallback
providers; model calls may incur charges. An investigation reads local
telemetry and writes a report directory. It does not modify services.

The benchmark command has separate fault-injection and scoring behavior; the
operator command can change the local lab. Review their help and the project
handoff before using them. They are not report-inspection commands.

## Keep the handoff reviewable

| Step | Coding-agent work | Engineer review |
|---|---|---|
| Evidence | Verify references and summarize uncertainty | Confirm report and transcript are the intended incident |
| Repair proposal | Locate the code and suggest a small patch | Inspect the diff and decide whether to apply it |
| Validation | Run focused checks and show output | Judge whether the checks cover the change |
| Release | No automatic Pager action | Use the team's normal approval and deployment process |

Pager's separate local `pagerops` tool can build a proposal tied to report
citations and deployment state, with an explicit operator decision. It is not
a remote control plane. The recorded E17 crash-recovery demo used an
**automated demo operator** and an investigation marked `budget_exhausted`; it
demonstrates local journal recovery, not human approval or a strict
investigation success. Details: [M5 demo](M5_DEMO.md), [E17](EVIDENCE.md#e17-guarded-rollback-and-crash-recovery-2026-11-14).
