# LatencyBudgetBurnSlow

## What it means
A sustained share of gateway requests are slower than 500ms. The latency SLO is 99% under 500ms, so the budget is 1%. This is the slow-burn page: 6 x 1% = 6% of requests over 500ms, measured over two windows:

- `service:http_slow_ratio:rate30m > 0.06`
- `service:http_slow_ratio:rate2m30s > 0.06`
- `service:http_requests:rate5m > 0.5` req/s (traffic guard)

The condition must hold for 30s. The long window confirms the slowness has lasted, and the short window confirms it has not recovered.

## Impact
- About one in seventeen user requests is slow. The effect is less visible than a fast burn, but the latency budget for the month is being spent.
- Slow requests tie up gateway workers and connections. If it continues, it turns into a fast burn or an error burn.
- Users on slow paths may abandon orders.

## First 5 minutes
1. Acknowledge and confirm the gateway is the service on this alert.
2. Find the start: compare `service:http_slow_ratio:rate30m` with `service:http_slow_ratio:rate5m`. A recent start points to a recent change. A slow climb over the whole window points to growing load or a resource leak.
3. Break it down by route in the duration histogram, so you know whether it is one path or all of them.
4. Check the ops ledger for deploys and flag changes in the last 2 hours.
5. Pick two slow traces in Tempo and note which span is the longest.
6. Post the start time and the affected route in the incident channel. This is not an emergency unless the fast burn also fires.

## Diagnosis
1. **Recent change.** Match the start time against deploys and flag changes. Gradual slowdowns after a change often come from a query that is fine on small data and slow on the real data.
2. **Growing load.** Compare request rate with the start time. A rate that grows steadily while latency also grows points to capacity. Check the CPU and memory of the service containers.
3. **Database.** Look for queries that have become slower over time, lock waits, and sessions in `idle in transaction`. Check the connection pool usage (see DBPoolSaturated).
4. **Downstream service.** Find the longest child span in slow traces. If it is in one dependency, check that dependency's own latency and its error ratio.
5. **Provider.** Slow payment or notification calls to the provider appear as long spans to the provider. Check the provider's status and timings.
6. **Leak.** Memory that grows steadily, followed by GC pauses or a restart, makes latency climb over hours. Check `docker stats` over the window.
7. **Host contention.** A neighbouring container using CPU or disk I/O on the same host slows the service with no errors. Compare host and container stats.

## Safe mitigations
- **rollback** the most recent deploy if it correlates with the start time.
- **set_flag** to turn off a changed feature flag on the slow path.
- **kill_db_session** for a session that has been running a long query or holding a lock for a long time, after identifying its owner.
- **create_index** for a confirmed slow query on a large table, built online and reviewed.
- **raise_cpu_limit** if the service is CPU-throttled at its limit.
- **scale** the service out if the load has grown and the dependencies have capacity.
- **restart** a single stateless instance that shows a leak, one at a time.

## Do NOT
- Do not restart Postgres or Redis for a slow burn. These are slow-moving problems, and a restart makes them worse for a while.
- Do not roll back a deploy that did not correlate with the start.
- Do not raise the gateway timeout to make the metric look better.
- Do not kill sessions you have not identified. Some are batch or migration jobs that look slow by design.

## After recovery
Watch `service:http_slow_ratio:rate30m` until it is under 1%. This window is long, so it can take 30 minutes or more to clear even after the fix. Write up the start time, the route, and the cause, and add any manual fix to the change queue.
