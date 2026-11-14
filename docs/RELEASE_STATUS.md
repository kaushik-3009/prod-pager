# Release completion ledger

Target: a reproducible incident-investigation lab, evaluated read-only agent,
sanitized portfolio, and a separate local operator-controlled rollback demo.
This is not a production SRE service or an autonomous remediation product.

| Area | State | Acceptance evidence / remaining work |
|---|---|---|
| Total model-call cap | Implemented and tested | Forced finalization stays inside the total; old 31-call fixture remains historical. |
| Request recovery | Implemented and tested | Committed request journal, cached responses, unknown attempts fail closed, immutable run identity. |
| Deadlines and cancellation | Implemented and tested | Whole-investigation POSIX deadline; cancelled campaigns stop owned workers and retain outcomes. |
| Context and spending controls | Implemented, conditional price assumption | Bounded local request envelope, server output cap, reservations before requests, partial charges retained, provider circuits. Provider billing is not independently guaranteed. |
| Deterministic scoring | Implemented and tested | Distinct schema/citation/strict/alternative/action outcomes; crashes and exhaustion remain failures; no denominator inflation. |
| Single-prompt baseline | Implemented and tested | One request, bounded fixed evidence, immutable resume, common schema/citation checks. |
| No-runbook ablation | Implemented | Same resource ceilings, explicitly different tool condition. |
| Two live models | Tool-call checks passed | GLM-5.3-flash/Morph and Claude Haiku 5.5/Anthropic; investigation outcomes are measured separately. |
| Liquid decision review | Compatibility and bounded shadow batch completed (E15/E16) | Three compatibility calls on one report retained two validation failures and one `supported` result. Ten available historical GLM reports were reviewed; all ten returned `supported`, six matched service plus mechanism, four met strict completion-gated scoring; ten missing reports were skipped. $0.00055846 total parsed Liquid cost. This does not establish false-positive rate, accuracy or calibration. |
| MiMo tool compatibility | Smoke call and reference campaign completed | The E15 tool smoke returned `ok`. The 20-specification study results are listed below; neither is a broad model reliability claim. |
| Paired live pilot | Serial pilot completed | Six condition records retained, including invalid citations and a deadline; not an accuracy benchmark. |
| Parallel-condition pilot | Recorded in E13 | Two observers on one TLS fault; three complete, two failed reports, one deadline; no runner failure. |
| Historical 100-case P2 evaluation | Archived, funding-stopped and incomplete | P2 retained 77 injected attempts, 74 detections, three `db-connection-hog` misses, one pre-injection cancellation and 22 unrun. Its 444 observed condition invocations are paired results. The original 100-attempt exit remains incomplete as historical evidence; it is not the active reduced follow-up scope. See [M4 interim report](M4_REPORT.md) and [E14](EVIDENCE.md#e14-two-observer-campaign-checkpoint-funding-stop-2026-11-11). |
| 20-specification MiMo reference | Complete (E16) | Lab alerting detected all 20 injected incidents; 60 MiMo outcomes across tool agent, single prompt and no runbooks. Tool-agent conditions: 0/20 valid, strict or remediation; single prompt: 3/20 valid, 1/20 strict, 3/20 remediation. 281 parsed responses cost $0.148494375216; 51 unknown reservations total $0.561; no 402 stop or active request. See [MIMO20 report](MIMO20_REPORT.md), [protocol](MIMO20_PROTOCOL.md), and [E16](EVIDENCE.md#e16-twenty-fault-reference-and-shadow-decision-study-2026-11-14). One host and one selected case per family do not establish model ranking or production accuracy. |
| M5 recovery demo | Automated local demonstration complete (E17) | Valid cited report was `budget_exhausted`, explicitly acknowledged by an automated demo operator. An intentional worker exit was reconciled to `executed`, duplicate execution rejected, and the health gate passed after 170.19 s. Not a human approval or strict investigator success. First two failed attempts remain retained. |
| M6 targeted finalization pilot | Complete; no completion improvement demonstrated (E18) | Alerts detected both selected injections; the runner reverted them. All four MiMo conditions timed out without reports. The 60-second reserve markers appeared, but follow-up requests were interrupted. The broader M6 improvement/promotion criteria remain unmet as backlog; there is no active study pending. |
| Approval proposal | Implemented and tested | Validates source report/citations and binds exact previous deploy/config and source hashes. |
| Approval authentication | Local operator boundary | Private token and HMAC files; OS identity recorded; not multi-user or production authentication. |
| Rollback concurrency and recovery | Implemented and tested | Shared advisory lock, stale/tampered/expired approvals rejected, uncertain writes require reconciliation. |
| Live rollback recovery and recording | Automated local demo recorded (E17) | Fault → evidence → proposal → automated demo operator acknowledgment → guarded local rollback → crash reconciliation → health gate. The report's budget exhaustion and automated approval are explicit; no human approval or strict investigation success is claimed. |
| Dependency reproducibility | Verified frozen installation | Python lock, package entry points, pinned tools, clean bootstrap. |
| Security checks | Passed at recorded source scopes | Python audit and CI secret scan passed; reachable x/net and Go standard-library findings patched. Go 1.27.4 scan has no reachable findings; see E12. |
| CI and integration | CI and site build passed at `b0f9926` | Integration passed at `88bc805`; runtime code is unchanged by the deployment configuration. Actual hosting checks are recorded separately in E19. |
| Public workspace | Live product interface | Search and filters, evidence replay, report and decision tabs, citation inspector, Markdown/JSON export and offline download. Public browser checks are recorded in E19. |
| Static deployment package | Current recorded UI verified locally | Digest-pinned non-root Nginx, read-only filesystem, private loopback port, security headers, healthy local probe. Same-database scan improved from 12 HIGH/CRITICAL findings to 0 on the actual running image; see E12a. |
| Public hosting and TLS | Live on Vercel | [prod-pager.vercel.app](https://prod-pager.vercel.app) serves the curated portfolio over HTTPS without login. Deployment uses Vercel CLI; source visibility is unchanged. See [E19](EVIDENCE.md#e19-vercel-production-deployment-2026-11-14). |
| License and collaboration | Implemented | MIT license, contribution/security guidance and release checklist. |
| Source delivery | Merged into `main` | Pull request #1 merged as `20317b9`; Vercel deployment setup is on `main` at `f1b7aa1`, and the interactive product release is `b0f9926`. |
| Product write-up and portfolio | Updated for E16–E18 | [Blog](BLOG.md), [portfolio](PORTFOLIO.md), [product overview](PRODUCT.md), and [integration guide](INTEGRATIONS.md) cover the investigation workflow, advisory check and operator boundary. |
| Final reports and slides | MIMO20, E17 and E18 reports complete; 10-slide product deck reviewed | The product PDF has 10 pages and zero print overflow; HTML navigation passed desktop/mobile checks. SHA-256: `c30dd673e2528e3d6161b75501926ca43fa207232b3e3bb2d4a275cea1850677`. Preserve E14 history alongside the reduced-scope MIMO20 study and negative M6 pilot. |
| Resume and portfolio claims | Evidence-limited | Describe a lab and measured experiments; no production uptime, general accuracy, provider ranking or assured billed-cost claim. |

Public infrastructure authentication, enterprise tenancy and production paging
integration are outside this lab release. All lab data is synthetic; raw database
ports, Docker controls, credentials and the approval server stay private. The
portfolio is the only intended public-facing component.

No status in this ledger substitutes for actual command output, run manifests,
CI receipts or the evidence log. Pending and blocked items must remain explicit.

## New-work budget accountability

The table covers the new MIMO20, compatibility, M5 and M6 work under the
authorized $2 ceiling. It excludes reused historical GLM and Haiku calls.
Unknown reservations are retained, not treated as free; parsed response costs
and reservations are not provider invoices.

| Work | Purpose | Parsed response costs | Unknown reservations |
|---|---|---:|---:|
| MiMo reference | 20 physical faults, three conditions | $0.148494375216 | $0.561 |
| MiMo compatibility | One tool-call smoke | $0.0000180774 | $0 |
| Liquid compatibility + review | Three compatibility calls and ten available historical GLM report reviews | $0.00055846 | $0 |
| M5 recovery demo | Three sequential investigation attempts | $0.03203941554 | $0.011 |
| M6 finalization pilot | Two faults, four reserve conditions | $0.010829647224 | $0.044 |
| **Total new work** |  | **$0.19193997538** | **$0.616** |

The resulting accounted amount is **$0.80793997538** (parsed charges plus
retained unknown reservations), under the $2 authorized ceiling. This is a
local evidence ledger total, not a confirmed account charge.
