# Product roadmap

Pager helps engineers inspect how an incident report was formed and whether
its evidence supports the proposed explanation. The current product is a
static recorded demo plus a local synthetic incident lab. The roadmap focuses
on making that review workflow easier to use and compare.

## Available today

- Search six recorded incident cases, replay their timelines, inspect cited
  report evidence and export Markdown or JSON in the
  [public workbench](https://prod-pager.vercel.app).
- Run a seven-service synthetic lab with alerting, observability and reversible
  fault scenarios from a source checkout.
- Produce a structured report from 14 read-only investigation tools, then
  inspect its transcript and score it offline.
- Prepare a typed Liquid D1.1 second opinion for a report, or use the separate
  local operator proposal workflow.
- Hand a saved report and transcript to a coding agent using the
  [report-first workflow](INTEGRATIONS.md).

The public site is prerecorded. It does not connect to live monitoring,
paging or cloud accounts. The current 20-fault study detected all 20 lab
injections, while tool-agent conditions produced no valid reports. Pager is
therefore an inspectable workbench for engineering and evaluation, not an
automated diagnosis service. See the [study report](MIMO20_REPORT.md).

## Next product improvements

### 1. Compare reports from two runs

Build an offline report-diff view for paired investigations. Show changes to
hypotheses, citations, unknowns and proposed actions, with direct links to both
transcripts. This would help engineers inspect the effect of a prompt, tool or
model change without collapsing distinct report outcomes into one score.

### 2. Make local setup easier to follow

Add a guided first-run path that checks prerequisites, brings up the lab,
selects a sample alert and points to the saved report. Keep provider
configuration explicit and let developers use replayed fixtures before
setting up credentials. The existing [quickstart](../README.md#try-the-local-lab)
is the current entry point.

### 3. Import a saved incident snapshot

Allow an operator to select a sanitized bundle of metrics, logs, traces and
deploy history for offline investigation. Preserve source, timestamps and
provenance; validate size and format before processing. This would let the
workbench examine a real incident snapshot without live production access.

### 4. Add a read-only coding-agent bridge

Expose explicit report lookup and cited transcript evidence to coding agents
through a future MCP server. Keep scorer data and injected-cause ground truth
outside that interface, and preserve artifact hashes and run selection. Today,
the documented handoff uses repository files directly; no MCP server is
implemented.

### 5. Consider read-only alert context import

If users need it, evaluate a user-selected Slack alert thread importer. Treat
messages as untrusted evidence, retain provenance and redact secrets. Pager
has no Slack integration today; live paging and autonomous action remain out of
scope.

## Measurement backlog

The selected 20-fault reference cohort and targeted finalization-reserve pilot
are complete. The pilot did not improve report completion, and the broader M6
promotion criteria remain unmet. No paid campaign is pending. Any new study
should begin with a bounded hypothesis and a review of the retained traces; it
should measure report validity, evidence quality, strict root cause and
remediation separately. See [MIMO20 report](MIMO20_REPORT.md),
[finalization report](FINALIZATION_REPORT.md) and [release status](RELEASE_STATUS.md).
