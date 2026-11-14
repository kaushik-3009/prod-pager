# Pager portfolio summary

Pager is an incident investigation workbench built around a practical question:
can an engineer trace an agent's explanation back to the operational evidence
it used? The project combines a seven-service fault-injectable lab, 14
read-only investigation tools, a cited report workflow, and offline scoring.
The [public workspace](https://prod-pager.vercel.app) presents searchable,
replayable recorded incidents with a citation inspector and Markdown/JSON
exports. The source checkout runs the synthetic lab locally.

## Selected engineering work

- Built a reproducible observability lab with metrics, logs, traces, deployment
  and feature-flag history, database activity, runbooks, alerting and reversible
  fault scenarios.
- Implemented 14 read-only evidence tools and structured incident reports;
  checked citations against transcripts and kept benchmark truth outside the
  investigator.
- Built an offline scorer that separates report validity, strict root cause,
  remediation and harmful actions, retaining failures and incomplete runs.
- Added durable model-request journaling, cached recovery, shared deadlines,
  cancellation, bounded request handling and explicit unknown-cost records.
- Implemented a distinct local operator workflow with report and deployment
  state binding, an approval journal and guarded rollback. E17 demonstrated
  crash reconciliation and duplicate rejection; the investigation report was
  `budget_exhausted` and the decision came from an automated demo operator.
- Added an optional typed evidence review. E15/E16 show compatibility and a
  small historical review batch; the sample does not establish accuracy or
  calibration.

## What the results mean

In the completed 20-fault study, lab alerting detected all 20 injected
incidents, but both tool-agent conditions produced 0/20 valid reports. The
single-prompt condition produced 3/20 valid reports, one strict root-cause
match and three correct remediations. These results show why the project keeps
reports, citations and scoring inspectable; they do not support production
accuracy claims. The prior 100-attempt M4 cohort stopped after 77 injected
attempts and remains an archived incomplete study. The targeted finalization
pilot also completed without improving report completion. See the
[MIMO20 report](MIMO20_REPORT.md), [M4 report](M4_REPORT.md), and
[finalization report](FINALIZATION_REPORT.md).

## Product scope

The public deployment is a static prerecorded portfolio. Source code, live
investigation, fault injection and the local operator workflow require the
source checkout. Pager is not connected to production monitoring or paging
services, does not autonomously repair services, and does not claim real-world
MTTR or customer adoption. Deployment and evidence details are in
[release status](RELEASE_STATUS.md) and the [evidence ledger](EVIDENCE.md).
