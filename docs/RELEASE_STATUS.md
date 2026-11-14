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
| 20-specification MiMo reference | Complete (E16) | 20/20 physical incidents detected; 60 MiMo outcomes across tool agent, single prompt and no runbooks. Tool-agent conditions: 0/20 valid, strict or remediation; single prompt: 3/20 valid, 1/20 strict, 3/20 remediation. 281 parsed responses cost $0.148494375216; 51 unknown reservations total $0.561; no 402 stop or active request. See [MIMO20 report](MIMO20_REPORT.md), [protocol](MIMO20_PROTOCOL.md), and [E16](EVIDENCE.md#e16-twenty-fault-reference-and-shadow-decision-study-2026-11-14). One host and one selected case per family do not establish model ranking or production accuracy. |
| M5 recovery demo | In progress | Fresh GLM investigation started from clean source `7d24`, with a $0.33 cap; fault-to-report-to-guarded-operator-action-to-measured-recovery recording remains pending. |
| Improvement loop | Pending M5 review | Planned two-pair targeted M6 pilot; retain paired outcomes and avoid general improvement claims from the small sample. |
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
| Product write-up and portfolio | Updated for E16 and M5/M6 status | [Blog](BLOG.md), [portfolio](PORTFOLIO.md), [product overview](PRODUCT.md), and [integration guide](INTEGRATIONS.md) cover the investigation workflow, advisory check and operator boundary. |
| Final report and slides | MIMO20 report complete; release slide review pending | Preserve E14 history alongside the reduced-scope E16 study; keep M5 recovery and M6 pilot visibly pending. |
| Resume and portfolio claims | Evidence-limited | Describe a lab and measured experiments; no production uptime, general accuracy, provider ranking or assured billed-cost claim. |

Public infrastructure authentication, enterprise tenancy and production paging
integration are outside this lab release. All lab data is synthetic; raw database
ports, Docker controls, credentials and the approval server stay private. The
portfolio is the only intended public-facing component.

No status in this ledger substitutes for actual command output, run manifests,
CI receipts or the evidence log. Pending and blocked items must remain explicit.
