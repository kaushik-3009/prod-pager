# Pager in your engineering workflow

Move an investigation from evidence review to an engineering handoff without
losing its context.

## Export from the workspace

Open an incident, choose **Report**, then export it as Markdown or JSON.
Markdown fits incident notes and code reviews. JSON keeps structured fields for
automation. Both exports travel with their evidence references.

## Hand an investigation to a coding agent

Give the exported record and relevant source checkout to Codex, Claude Code or
your coding agent. Use a focused review brief:

```text
Review this investigation and its cited evidence.
1. Trace the finding to its source signals.
2. Identify the relevant code path and unresolved questions.
3. Propose a focused patch with evidence references.
4. Run the checks that cover the change and include their output.
5. Prepare the patch for an engineer's review.
```

## Use the investigation CLI

In the source checkout, Pager provides commands for new investigations, report
inspection and decision review. The [development guide](https://github.com/kaushik-3009/prod-pager#source-and-project-details)
contains setup instructions.

```bash
pager report runs/incident/agent --json
pager review --agent-dir runs/incident/agent --out runtime/review --json
```

A review with `--live` uses the configured OpenRouter account and Liquid D1.1.
The result is a typed assessment of whether the cited evidence supports the
report or calls for more investigation.

## Review and release

| Stage | Pager context | Engineering action |
|---|---|---|
| Investigation | Finding, evidence and open questions | Inspect the cause and source signals |
| Repair | Markdown or structured JSON record | Prepare a focused patch |
| Validation | Report references and relevant code | Run checks and review their output |
| Approval | Proposed action and deployment state | Record the operator decision |

The source operator tool binds approvals to a report and the current deployment
state. Report review, code review and action approval each remain explicit
steps in the workflow.
