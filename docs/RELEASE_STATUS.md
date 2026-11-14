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
| Liquid decision review | One live compatibility result recorded in E15 | Three requests used one historical report; the third returned canonical `liquid/d1.1-20261027`, `supported`, six cited items with partial evidence. Two response-validation failures remain retained. Total reported cost: $0.00010968. This is not accuracy or calibration evidence. |
| MiMo tool compatibility | One smoke call recorded in E15 | `xiaomi/mimo-v2.6-flash` made a tool call through Darkbloom and returned `ok`; one call only, not campaign evidence. |
| Paired live pilot | Serial pilot completed | Six condition records retained, including invalid citations and a deadline; not an accuracy benchmark. |
| Parallel-condition pilot | Recorded in E13 | Two observers on one TLS fault; three complete, two failed reports, one deadline; no runner failure. |
| 100-case evaluation | Funding-stopped, incomplete | P2 retained 77 injected attempts, 74 detections, three `db-connection-hog` misses, one pre-injection cancellation and 22 unrun. Its 444 observed condition invocations are paired results, not completion of the 100-attempt exit. See [M4 interim report](M4_REPORT.md) and [E14](EVIDENCE.md#e14-two-observer-campaign-checkpoint-funding-stop-2026-11-11). |
| 20-specification MiMo reference | In progress; no final result | Active [MIMO20 protocol](MIMO20_PROTOCOL.md): one selected specification per portable fault, three MiMo conditions, existing GLM rows reused for a noncontemporaneous matched comparison. Launched from clean `1b75219`. New paid calls are capped at $2 overall ($1.50 MiMo, $0.25 Liquid, $0.25 buffer), with conditional reservations, one attempt per request, durable HTTP 402 stop and serial physical-run lock. Preserve all failures and unknown charges; do not claim the planned cohort complete until its ledger and outcomes are reviewed. |
| Improvement loop | Pending after evaluation | Classify measured failures, make targeted changes, then run a separately labeled matched follow-up. |
| Approval proposal | Implemented and tested | Validates source report/citations and binds exact previous deploy/config and source hashes. |
| Approval authentication | Local operator boundary | Private token and HMAC files; OS identity recorded; not multi-user or production authentication. |
| Rollback concurrency and recovery | Implemented and tested | Shared advisory lock, stale/tampered/expired approvals rejected, uncertain writes require reconciliation. |
| Live rollback recovery and recording | Pending | Fault → evidence → proposal → explicit operator approval → rollback → measured recovery. Any automated demonstration is labeled accordingly. |
| Dependency reproducibility | Verified frozen installation | Python lock, package entry points, pinned tools, clean bootstrap. |
| Security checks | Passed at recorded source scopes | Python audit and CI secret scan passed; reachable x/net and Go standard-library findings patched. Go 1.27.4 scan has no reachable findings; see E12. |
| CI | CI and integration passed at `abf5859` | Independent Python, Go, rule, lint, type and security jobs; integration is separate. Newer changes require fresh checks; paid checks are manual-only. |
| Public demo | Built and browser-checked | Real recorded cases, clear failure states, citations, safe Markdown and mobile layouts; no paid or write controls. |
| Static deployment package | Current recorded UI verified locally | Digest-pinned non-root Nginx, read-only filesystem, private loopback port, security headers, healthy local probe. Same-database scan improved from 12 HIGH/CRITICAL findings to 0 on the actual running image; see E12a. |
| Public hosting and TLS | External permission blocker | GitHub returns 403 for Pages management and repository creation. No private source visibility was changed. No public URL or TLS deployment is claimed. |
| License and collaboration | Implemented | MIT license, contribution/security guidance and release checklist. |
| Source delivery | Pushed; draft PR open | `codex/release-candidate`, pull request #1. Final integration/tag wait for gates. |
| Product write-up and portfolio | Updated for E15 and active MIMO20 scope | [Blog](BLOG.md), [portfolio](PORTFOLIO.md), [product overview](PRODUCT.md), and [integration guide](INTEGRATIONS.md) cover the investigator, advisory decision check and operator review. No MIMO20 outcome is claimed while the run is in progress. |
| Final report and slides | Pending campaign review | Preserve E14 history and add any final reference results and failure analysis only after the MIMO20 ledger is reviewed. |
| Resume and portfolio claims | Evidence-limited | Describe a lab and measured experiments; no production uptime, general accuracy, provider ranking or assured billed-cost claim. |

Public infrastructure authentication, enterprise tenancy and production paging
integration are outside this lab release. All lab data is synthetic; raw database
ports, Docker controls, credentials and the approval server stay private. The
portfolio is the only intended public-facing component.

No status in this ledger substitutes for actual command output, run manifests,
CI receipts or the evidence log. Pending and blocked items must remain explicit.
