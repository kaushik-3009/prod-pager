# Build an incident workbench that shows its evidence

An alert gives an engineer a symptom and a deadline. Pager brings the next
investigation steps into one reviewable path: follow a recorded incident,
replay its timeline, inspect a report's citations, then export the report for a
code review or coding-agent handoff. Its public workspace contains searchable,
prerecorded cases; the local source checkout adds a fault-injectable service
lab for engineers who want to run a new investigation.

The engineering question behind the product is simple: can a person verify
where an agent's explanation came from? Pager's seven-service lab supplies
metrics, logs, traces, changes and runbooks through 14 read-only tools. The
investigator writes evidence references and uncertainties into a structured
report. Scoring happens afterward, outside the investigator. The results are
mixed, and the artifacts preserve that: a plausible explanation is not the
same as a correct diagnosis. See the [design](DESIGN.md) and [evidence log](EVIDENCE.md).

## Keep investigations inside their limits

The first live M3 investigation exposed a bookkeeping mismatch. Three Morph runs each produced 31 parsed model responses against a configured limit of 30 because the graph could force a final response after the investigative call budget. The records also lacked HTTP-attempt counts, so parsed successful responses could not show whether failed or retried requests were billable. Those amounts were explicitly partial, not invoice totals. The [M3 report](M3_REPORT.md) preserves the original behavior and its limits rather than rewriting that history.

The release work addressed the runner boundary: a committed request journal, cached response recovery, fail-closed handling for unknown attempts, immutable run identity, shared investigation deadlines and cancellation of owned workers. Reservations happen before requests, and incomplete outcomes remain in the scorecard. Advertised prices and bounded local requests support those reservations, but they cannot guarantee a provider's final bill. The implementation and check scopes are described in [E12](EVIDENCE.md#e12-release-guardrails-reproducibility-and-security-checks-2026-11-11) and [E12a](EVIDENCE.md#e12a-static-deployment-image-security-patch-2026-11-11).

The two one-case M4 pilots then tested the process and scorer, not model quality. Both detected their injected fault. In the serial pricing-flag case, four of six conditions produced complete cited reports, one missed the deadline and one submission failed citation validation; strict RCA was 4/6 and remediation was 3/6. In the paired certificate case, three reports were complete, two failed validation and one hit the deadline; strict RCA and remediation were each 3/6. A Claude single-prompt report put prose where evidence IDs belonged, and the validator rejected it. Keeping that submission visible is more useful than repairing it after the fact. These outcomes are in [E13](EVIDENCE.md#e13-serial-and-paired-process-engineering-pilots-2026-11-11), with transcripts and request ledgers in the linked archive.

Six rows from one physical incident are paired observations, not six independent faults. The pilots also differ in fault, source state and concurrency. They support neither a model ranking nor a general success rate.

## Keep a second opinion downstream of the investigation

The main product question remains whether an investigator can gather useful
signals, test competing hypotheses and produce a report whose citations lead
back to the telemetry and operational history. A second model can help an
operator challenge that report, but it has a narrower role: decide whether the
cited evidence supports the report or whether more investigation is needed.
It does not produce the original evidence, score against truth, or approve an
action. The operator reviews the report and proposed action last.

E15 records one successful Liquid D1.1 compatibility response on a historical
`notifications-timeout-config` report. It returned `supported` for six cited
items, with at least one excerpted and the review marked partial. Two earlier
responses failed client validation and remain in the record. All three calls
reported $0.00010968 together. This demonstrates one working typed decision
path and retained error handling; it does not measure diagnostic accuracy,
reliability or calibration. See [E15](EVIDENCE.md#e15-liquid-decision-check-and-mimo-tool-compatibility-2026-11-14).

The selected 20-fault reference completed with 20/20 detection and 60 MiMo
condition observations. The two tool-using conditions each produced 0/20 valid
reports; the single-prompt baseline produced 3/20 valid reports, 1/20 strict
root-cause matches and 3/20 exact remediations. The 281 parsed model responses
totaled $0.148494375216; 51 unknown reservations totaling $0.561 remain
explicit. There was no 402 stop, and no request remains active. These outcomes
are a result from this selected one-host study, not a production or broad model
accuracy claim. The [report](MIMO20_REPORT.md), [protocol](MIMO20_PROTOCOL.md)
and [E16](EVIDENCE.md#e16-twenty-fault-reference-and-shadow-decision-study-2026-11-14)
preserve the selection, paired-record definitions, costs and archived evidence.

Liquid reviewed the ten available historical GLM tool-agent reports; it
returned `supported` for all ten, while ten missing reports were skipped. Six
of the ten matched both primary service and mechanism, and four met strict
completion-gated scoring (two otherwise matching reports had exhausted their
budgets). Three additional mechanism labels were broader and one service was
an accepted component alternative. This is not a false-positive estimate or
evidence that Liquid is right or wrong: its decision saw cited excerpts, not
benchmark truth. No Liquid review calls were made on the new MiMo reports.
The earlier 100-attempt P2 proposal remains historical; its funding-stopped
outcomes are preserved in E14.

## When a campaign should stop

The first scale cohort followed the predeclared 100-incident plan with six observers per physical case. Its first queue-poison incident paged in 44 seconds, but all three Morph conditions encountered upstream HTTP 429 errors. The other observers produced one complete cited report, one invalid submission and one budget-exhausted run. After those six outcomes were saved, the operator stopped the campaign. The next injection was cancelled before it began; 98 physical cases and their condition records remained unrun.

A later one-request smoke check succeeded for Morph and Relace, while Darkbloom returned 429. That does not prove why the earlier requests failed; six-observer concurrency is a plausible contributor, not an established cause. The original aborted cohort remains separate in the archive.

The prospectively amended two-observer P2 cohort also stopped before its planned 100 physical attempts. It retained 77 injected attempts, 74 detections and three `db-connection-hog` misses, plus one cancelled pre-injection attempt and 22 unrun cases. Six conditions yielded 444 observed invocations across the 74 detected incidents; those are paired observations, not 444 independent faults. Five HTTP 402 responses occurred in case 076 and two Anthropic HTTP 429 responses in case 052. The campaign's local $10 reservation still had headroom, but account credits were unavailable. Account billing totals and key identifiers are not part of the evidence. At that time, a top-up was requested asynchronously and a same-run continuation for indices 078–099 was proposed. The later, reduced MIMO20 follow-up is now complete; it did not resume or overwrite P2. See the [interim M4 report](M4_REPORT.md) and [E14](EVIDENCE.md#e14-two-observer-campaign-checkpoint-funding-stop-2026-11-11); the [protocol](M4_PROTOCOL.md) explains the 100 physical attempts and 600 planned paired condition records.

## Keep action review with the operator

Pager's investigation tools remain read-only. A separate local `pagerops` process forms a rollback proposal from a validated report; execution checks its evidence citations and binds the decision to the exact deployment state. The E17 demo completed the guarded local rollback and crash-reconciliation path: an intentional worker exit was reconciled, duplicate execution rejected, and the health gate passed after 170.19 seconds. The valid cited report remained `budget_exhausted`; an **automated demo operator**, not a human, explicitly acknowledged it. The investigator did not achieve a strict completion score. This is a single-user local boundary, not production authentication or a remote control plane. See [E17](EVIDENCE.md#e17-guarded-rollback-and-crash-recovery-2026-11-14), [ADR-0016](ADR/0016-guarded-campaign-and-operator-boundary.md) and [release status](RELEASE_STATUS.md).

## Make the workbench reliable on disk and screen

A release check found an updated Go standard-library advisory. The toolchain was patched, and the recorded `govulncheck` run reported no reachable findings at that source scope. Separately, the digest-pinned static Nginx image scan found 12 HIGH/CRITICAL package findings; a candidate built from signed Alpine updates showed zero at those severities against the same database. Package presence is not exploitability, and neither result promises future vulnerability status. The exact scope is in [E12 and E12a](EVIDENCE.md#e12a-static-deployment-image-security-patch-2026-11-11).

Browser testing found a different kind of release defect: at a 390-pixel viewport, an incident report's panel measured 971 pixels wide even though the page itself did not overflow. The mobile grid's minimum-content width caused the clipping. Constraining that grid and removing decorative hero art from the narrowest layout brought all six report views inside the 348-pixel panel; a follow-up Chromium check found no report elements outside its bounds. A passing page-level overflow check would not have caught this. The static portfolio is now deployed at [prod-pager.vercel.app](https://prod-pager.vercel.app) using the Vercel CLI, with a downloadable local bundle. The earlier GitHub Pages permission failure remains part of the release history; [E19](EVIDENCE.md#e19-vercel-production-deployment-2026-11-14) records the public hosting checks.

## Where product work goes next

The amended P2 cohort is funding-stopped and incomplete; its history remains
preserved in E14 and was not replaced by the completed reference. The selected
20-case study is complete. M5's automated local recovery demo is recorded in
E17 with the investigation's budget exhaustion and automated-approval limits
made explicit. M6's two-fault, four-condition reserve pilot is recorded in
[E18](EVIDENCE.md#e18-finalization-reserve-pilot-2026-11-14): alerts detected
both injections and the runner reverted them, but every investigator condition hit the deadline with
no report. The 60-second reserve did not show a completion gain. The targeted
measurement is closed; broader M6 improvement criteria remain unmet, with no
active study pending.
