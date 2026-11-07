# LatencyBudgetBurnFast

## What it means
The user-facing latency SLO is 99% of gateway requests completing in under 500ms. The budget is therefore 1% of requests slower than 500ms. This page fires when the slow fraction is burning that budget at 14.4 x, which is 14.4% of requests over 500ms:

- `service:http_slow_ratio:rate5m > 0.144`
- `service:http_slow_ratio:rate30s > 0.144`
- `service:http_requests:rate5m > 0.5` req/s (traffic guard)

The rule is computed on `service="gateway"` only, because the gateway is the only user-facing SLO. A slow internal service only shows up here once it slows the gateway down. The condition must hold for 15s.

## Impact
- More than one in seven user requests take longer than half a second. Users notice this as a sluggish site and as timeouts at the client, which often lead to retries and more load.
- Retries can make the problem worse. A slow gateway with retrying clients can push the request rate up.
- If the slowness comes from one dependency, every path through that dependency is affected, usually order placement.

## First 5 minutes
1. Acknowledge and check the gateway is the only service firing. If other latency alerts are firing for other services, the cause is probably downstream.
2. Confirm the shape: `service:http_slow_ratio:rate30s` and `service:http_slow_ratio:rate5m` over the last hour. A sudden step suggests a change. A rise under load suggests saturation.
3. Find the slow route. Use the duration histogram by route, and check the top slow traces in Tempo for the gateway.
4. Check the ops ledger for deploys and flag changes in the last 60 minutes.
5. Check whether the error budget alerts are also firing. Errors and latency together often mean one overloaded dependency.
6. Post the slow ratio and the suspected route in the incident channel.

## Diagnosis
1. **Recent change.** A deploy or flag flip right before the step is the first candidate. Check the ops ledger, then compare the trace span durations before and after.
2. **Which hop is slow.** In a slow trace, find the longest child span. It tells you whether the time is in the gateway itself, in auth, in orders, or in a downstream call.
3. **Database slow queries.** Look at `pg_stat_activity` for statements with a long `query_start`, and for sessions waiting on `Lock`. A missing index or a lock held by an idle-in-transaction session can cause a sudden slowdown.
4. **Redis latency.** Check auth session lookups for slow responses and for timeouts in logs. A Redis that is out of memory or saturated slows every session check.
5. **Provider latency.** If the slow span is the payments or notifications call to the provider, the provider is slow. Check the provider's response times in traces and its status.
6. **CPU throttling.** `docker stats` for the services on the path: a CPU at its limit with throttling explains latency with no errors.
7. **Noisy neighbour on the host.** Another container using a large share of host CPU, memory, or disk I/O slows everything on that host. Compare `docker stats` across containers.
8. **Garbage collection or connection churn.** Long GC pauses, or connection pools opening new connections for each request, look like slow requests with no error.

## Safe mitigations
- **rollback** the most recent deploy of the slow service if step 1 correlates with onset.
- **set_flag** to turn off a feature flag on the slow path.
- **kill_db_session** for a long-running or lock-holding session that is clearly the cause. Identify the owner first.
- **create_index** for a confirmed hot query that scans a large table, built online and reviewed before it runs.
- **raise_cpu_limit** for a container that is CPU-throttled at its limit.
- **scale** the slow service out by adding instances, if the load is real and the dependencies can take it.
- **stop_container** of a misbehaving job that shares the host with the slow service, if it is the noisy neighbour and it is not required for the user path.

## Do NOT
- Do not restart Postgres or Redis to clear latency. A restart makes the next minutes slower for everyone.
- Do not roll back a service whose deploy did not correlate with the onset.
- Do not add an index on a production table during peak traffic without an online build and a review.
- Do not raise timeouts on the gateway to hide the latency. That moves the problem to the users and the connection pools.
- Do not stop a container without confirming what it does.

## After recovery
Confirm `service:http_slow_ratio:rate5m` is back under 1% for 10 minutes. Record the slow route and span, and open a follow-up for any fix that was applied by hand (for example an index or a limit change) so it goes through the normal change path.
