# ErrorBudgetBurnSlow

## What it means
A service has a sustained elevated 5xx ratio. This is a slow burn: at this rate the availability budget is gone in days, not hours. It fires when both windows exceed 6 x 0.5% = 3%:

- `service:http_error_ratio:rate30m > 0.03`
- `service:http_error_ratio:rate2m30s > 0.03`
- `service:http_requests:rate5m > 0.5` req/s (traffic guard)

The condition must hold for 30s. The long window means the problem has been going on for a while, and the short window means it has not stopped yet.

## Impact
- A constant fraction of requests to `{{ $labels.service }}` are failing. Users see intermittent errors and retries, not a full outage.
- The budget for the month is being spent. If it runs out, the team freezes changes.
- Slow burns are often the early stage of a fast burn. Treat it as a real problem, not background noise.

## First 5 minutes
1. Acknowledge and note the `service` label.
2. Find when it started. Run `service:http_error_ratio:rate30m` and `service:http_error_ratio:rate5m` side by side over the last 2h. A step change points to a change event. A slow ramp points to a resource or leak problem.
3. Break it down by route or code: `sum by (code) (rate(http_server_requests_total{service="<svc>",code=~"5.."}[5m]))`.
4. Check the ops ledger for deploys and flag changes in the window.
5. Check whether `EdgeAvailabilityBurnSlow` or `CrashLooping` is also firing for the same service. Those can explain the error ratio.
6. Note in the channel that this is a slow burn, so the team can plan a fix without treating it as an outage.

## Diagnosis
1. **Step change or ramp.** A step at a specific time that matches a deploy or flag change points to that change. Check it first.
2. **Partial rollout.** A deploy that reached only some instances produces a steady fraction of errors. Compare per-instance error counts if the metrics carry an instance label.
3. **Intermittent dependency failure.** Look for timeouts and connection resets in logs for calls to auth, inventory, payments, or the provider. Check the dependency's own error ratio.
4. **Connection pool or limits.** Look for `too many open files`, `connection pool exhausted`, or `timeout acquiring connection` in logs. Check `DBPoolSaturated` and the fd count of the service container.
5. **Memory growth.** Memory that keeps climbing until restarts, or GC pauses that cause timeouts, point to a leak. Check `docker stats` over time.
6. **Disk.** `No space left on device` or failed writes to a log or data volume produce errors that look random. Check disk on the host.
7. **Certificates.** Certificate expiry or a bad chain makes calls fail intermittently in some clients. Search logs for `certificate` and `x509`.

## Safe mitigations
- **rollback** the most recent deploy if the step change in step 1 matches it.
- **set_flag** to turn off a changed feature flag in the window.
- **clean_disk** if the host or volume is full and the errors are write failures. Only remove known rotated logs and caches, never data.
- **raise_fd_limit** if the service is hitting its open-file limit.
- **rotate_cert** if a certificate has expired or is about to, and the rotation procedure has been checked.
- **restart** a single stateless instance that shows a leak or a stuck connection pool, one at a time.

## Do NOT
- Do not restart every instance to clear a slow burn. You will lose the evidence of the cause, and you may cause a traffic spike.
- Do not roll back a deploy that started after the errors began.
- Do not restart Postgres or Redis without evidence they are the cause.
- Do not raise a limit without checking what it protects. A higher fd or pool limit can push a database or host over its own limit.
- Do not clear the rate limit or circuit breaker config to make the metric look better.

## After recovery
Watch `service:http_error_ratio:rate30m` until it is under 0.5%, which may take up to 30 minutes because the window is long. Write up the cause and the time it started, so the budget spend is accounted for in the monthly review.
