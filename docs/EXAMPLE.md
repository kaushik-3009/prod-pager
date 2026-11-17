# One investigation, start to finish

One run from E14 ([evidence](EVIDENCE.md)), copied from the raw archive and
trimmed. Incident 014, condition `claude-tool_agent` (Claude Haiku 5.5, tool
agent, with runbooks).

Archive path:
`evidence/m4-funding-stop-20261111.tar.gz` →
`m4-release100-p2-20261111/conditions/claude-tool_agent/incidents/014-flag-new-pricing/`

## The incident

| | |
|---|---|
| Fault | `flag-new-pricing`: a product manager turns on `new_pricing`, which breaks a code path in `orders` |
| Decoy | a harmless `notifications` deploy, "Bump dependencies (#394)", 3 seconds after the flag flip |
| Load | 28 requests/s |
| First alert | `ErrorBudgetBurnSlow/orders`, 63.1 s after injection |

The agent starts with the alerts only. Ground truth is written to disk after
every condition has finished.

## What the agent did

21 tool calls over 11 model calls, 50.5 s, $0.0164. Each tool result gets an
evidence id for the report to cite.

| Id | Tool | Input |
|---|---|---|
| E1 | `alerts_active` | |
| E2 | `dependency_health` | |
| E3 | `recent_changes` | last 60 min |
| E4 | `logs_search` | orders, ERROR, 10 min |
| E5 | `db_activity` | |
| E6 | `feature_flags` | |
| E7, E9 | `trace_get` | two failing traces |
| E8, E10, E11, E18, E20, E21 | `logs_search` | orders, narrowing on "pricing" |
| E12, E14, E17 | `promql_range` | orders 5xx rate (wrong metric name; no series) |
| E13 | `container_describe` | orders |
| E15 | `traces_search` | orders errors |
| E16 | `promql_instant` | orders memory (no series) |
| E19 | `runbook_search` | "new_pricing feature flag orders" |

Three of the tool results it later cited (E2 trimmed to five rows, without
its `edge` column):

```text
E2 dependency_health
  service       up    rps   err%   p99ms  deps
! gateway       1    28.0    7.0     134  auth, orders, inventory
! orders        1    11.6   16.9     343  inventory, payments, postgres, redis
  inventory     1    25.4    0.0      41  postgres, redis
  payments      1     5.3    0.0     212  provider, postgres
  notifications 1     5.3    0.0      98  provider

E3 recent_changes
2026-11-11 10:06:48Z  deploy  notifications  v1.0.0->v1.1.0 by ci-deploy-bot: Bump dependencies (#394)
2026-11-11 10:06:45Z  flag    new_pricing=true by pm-console

E21 logs_search (orders, ERROR, "pricing failed", 5 min)
324 lines, 1 template: 324x pricing failed
```

## Rejected reports

The first two `submit_report` calls were rejected. The first put annotated
ids in the citation fields (`"E2: inventory 0% errors, 41ms p99"` instead of
`"E2"`); the second replaced them with plain sentences. The third attempt
passed. Single-prompt mode has no second attempt, and this is why Haiku's
single-prompt condition produced no valid report in E14.

## The report (trimmed)

> **Root cause:** orders / `feature_flag`. The pm-console flip of new_pricing
> to true at 10:06:45 turned on a pricing path in orders that fails for most
> requests ('pricing failed' 324 times in 5 min). Each failure returns a 5xx
> that gateway passes to users, so orders' error ratio went from about 0% to
> about 17%.
>
> **Ruled out:** a downstream dependency (E5, E2, E7, E9: no blocked locks,
> inventory and payments at 0% errors); the notifications deploy (E2, E3:
> notifications at 0% errors and not on the orders path).
>
> **Left open:** orders memory pressure (E13, E16), noted as inconsistent but
> unsupported.
>
> **Remediation:** `set_flag new_pricing=false` (cites E3, E6, E21, E2).
> Confidence 0.75.
>
> **Unknowns:** no pricing span in the sampled traces; logs do not name the
> exception; "I did not confirm in the code that new_pricing gates the failing
> branch."

## Score

| Check | Result |
|---|---|
| Status | complete, report valid |
| Service | orders ✓ |
| Mechanism | feature_flag ✓ |
| Strict root cause | correct |
| Proposed action | `set_flag new_pricing=false`, listed as acceptable; not harmful (harmful would be restarting postgres or redis, or rolling back orders or inventory) |

`pagerops` executes only deploy rollbacks, after a human approves them, so a
flag change like this one is left to the operator.

## Other observations

- Four PromQL queries returned no series: three used `http_requests_total`,
  which this lab does not export (it exports `http_server_requests_total`),
  and one used a container metric that is not scraped. The agent concluded
  "Prometheus has no orders metrics", which is wrong, and listed it as an
  unknown rather than inventing a rate.
- Its first model call asked for alerts, the dependency table and recent
  changes. That third result, E3, already showed both the flag flip and the
  decoy deploy.
- Across the 74 incidents, this configuration got the strict root cause in 42
  and proposed a harmful fix in 2 of 65 valid reports (corrected scorer; see
  [results](RESULTS.md#harmful-fixes)).
