# ErrorBudgetBurnFast

## What it means
A service is returning 5xx responses fast enough to exhaust its availability error budget in hours. The SLO is 99.5% non-5xx per service, so the budget is 0.5%. The page fires when both of these hold:

- `service:http_error_ratio:rate5m > 0.072` (14.4 x 0.5%)
- `service:http_error_ratio:rate30s > 0.072`
- `service:http_requests:rate5m > 0.5` req/s (traffic guard, so an idle service never pages)

The condition must hold for 15s. The 30s window means it clears quickly once errors stop. The label `service` tells you which service is burning.

## Impact
- Every request routed through the affected service that hits a 5xx is a failed user action.
- If the service is `gateway`, every user path is affected. If it is `orders`, order placement is failing.
- Order placement is a multi-step flow (reserve stock, charge, commit, publish). A 5xx in the middle can leave stock reserved or a charge half-applied. Check this before you call the incident over.

## First 5 minutes
1. Acknowledge the page and write down the `service` label and the time of the first firing.
2. Confirm scope: `sum by (service) (rate(http_server_requests_total{code=~"5.."}[1m]))` and `service:http_error_ratio:rate30s`. Is it one service or several?
3. Check the edge view: `service:edge_probe_error_ratio:rate5m`. If probes are failing too, this is user-visible.
4. Pull the ops ledger for deploys and flag changes in the last 60 minutes for the affected service.
5. Open one failing trace in Tempo and find the first hop that returned 5xx. That tells you whether the service is failing itself or passing a downstream error through.
6. Post a status line in the incident channel with the service, the error ratio, and whether a deploy or flag change is in the window.

## Diagnosis
Work through these in order. Stop when one explains the onset.

1. **Recent change.** Compare the onset with the ops ledger (`ops.deploys` and flag-change records). Find the onset with `service:http_error_ratio:rate30s` over the last 2h. A deploy or flag flip within a few minutes before onset is a strong candidate.
2. **Downstream failure.** If `gateway` is returning 5xx, check which upstream it is calling and whether that upstream's own 5xx ratio is also high. Errors that start in a dependency show up as 5xx in every caller. Check the top error log templates in Loki, filtered by `service`, for `level=error`.
3. **Database.** Look at `pg_stat_activity` for sessions in `Lock` wait events, long-running statements, and `idle in transaction`. Check for `deadlock detected` or `too many connections` in service logs.
4. **Redis.** Check auth and orders logs for `connection refused`, timeouts, or `OOM command not allowed`. A Redis problem affects sessions (auth) and the event stream (orders).
5. **Resource limits.** `docker stats` for the service container: CPU throttling, memory near its limit, restart count. `docker inspect` for `OOMKilled` in the container state.
6. **Third party.** If payments or notifications are failing, check the provider call errors and latency in traces. Provider 5xx and timeouts surface as your 5xx.
7. **TLS or DNS to a dependency.** Logs containing `certificate`, `x509`, or `no such host` mean the failure is in the network path, not the code.

## Safe mitigations
- **rollback** the most recent deploy of the affected service, but only if step 1 shows it correlates with onset.
- **set_flag** to turn off a feature flag that changed in the window, if the flag change correlates.
- **restart** a single stateless service instance (gateway, auth, orders, inventory, payments, notifications, worker) when the diagnosis points to a wedged process and no deploy or flag explains it. Restart one instance at a time and watch the ratio.
- **kill_db_session** for a session that is blocking others (see DBPoolSaturated for how to pick one).
- **raise_cpu_limit** or **scale** if throttling is the confirmed cause.

## Do NOT
- Do not roll back a service whose deploy did not correlate with the onset. A rollback under pressure that changes nothing costs time and can hide the real cause.
- Do not restart Postgres or Redis unless one of them is the confirmed cause. A restart drops every session and every in-flight stream read.
- Do not restart all services at once.
- Do not edit or silence the alert rule during the incident.
- Do not replay failed order requests by hand. Confirm the order path is idempotent first, or you will double-charge.

## After recovery
Confirm the ratio is back under 0.5% for 10 minutes, then check whether any orders were left half-applied. Record the cause and the change in the ops ledger, and open a follow-up if the root cause was not a rollback.
