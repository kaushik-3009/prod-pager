# Pager roadmap

Pager brings incident records, investigation reports and evidence citations into an interactive workspace. The current release includes the hosted and offline replay workspace, desktop launchers, a local seven-service investigation lab, report export, offline scoring and a separate operator review workflow.

## Next product work

### P0 — Import an incident bundle and keep a local workspace

Let an engineer import a sanitized incident bundle containing timestamped metrics, logs, traces and deployment context, then investigate it without connecting Pager to a live account. Persist imported cases, notes and saved filters between launches.

Acceptance:

- A documented bundle format validates required fields, timestamps, source metadata and size before import.
- The workspace shows imported cases beside recorded cases and preserves source provenance when replaying and exporting.
- A user can save, rename, reopen and delete imported cases and filters across application restarts.
- An imported case can be investigated and exported without its data being sent to a hosted service.

### P1 — Add read-only source connectors

Add user-configured connectors for commonly used paging and observability sources, starting with one alert source and one telemetry source. Import the selected incident window into the same provenance-preserving workspace used for bundles.

Acceptance:

- Users choose the account, incident and time window before data is read.
- Credentials remain in local secure storage and are never included in reports or exports.
- Imported events retain source, timestamp and identifier, and can be traced from report citations.
- Connector failures and partial data appear in the investigation record as explicit unknowns.

### P1 — Add a decision-review handoff for coding agents

Provide a structured interface for a coding agent to retrieve an explicitly selected report and its cited transcript evidence, then submit a review or patch proposal for an engineer to inspect.

Acceptance:

- A request identifies the report and run explicitly and returns only report-linked evidence.
- Injected-cause ground truth and scorer-only data stay outside the interface.
- The response includes citations, unknowns and a suggested next step, with no authority to change a service or approve deployment.
- An engineer can inspect the review and proposal in Pager and export the interaction record.

## Research and validation

The fault catalogue and offline scorer make it possible to measure alert detection, report validity, evidence support, root cause and remediation separately. Future changes should use bounded comparisons and retain the per-case records needed to inspect failures and regressions. Study details and historical outcomes are preserved in the [MIMO20 report](MIMO20_REPORT.md), [finalization report](FINALIZATION_REPORT.md) and [evidence ledger](EVIDENCE.md).

For present workflows, see the [product overview](PRODUCT.md) and [coding-agent integration guide](INTEGRATIONS.md).
