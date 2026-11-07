# Pager runbooks

One runbook per alert in `deploy/prometheus/rules/slo.yml`. Start here when a page fires: find the alert name, open its runbook, and follow the first five minutes before anything else.

## Alert index

| Alert | Severity | What it measures | Runbook |
|---|---|---|---|
| ErrorBudgetBurnFast | critical | 5xx ratio burning 14.4x budget (7.2%) on 5m and 30s | [ErrorBudgetBurnFast.md](ErrorBudgetBurnFast.md) |
| ErrorBudgetBurnSlow | critical | 5xx ratio burning 6x budget (3%) on 30m and 2m30s | [ErrorBudgetBurnSlow.md](ErrorBudgetBurnSlow.md) |
| LatencyBudgetBurnFast | critical | Gateway requests over 500ms at 14.4% on 5m and 30s | [LatencyBudgetBurnFast.md](LatencyBudgetBurnFast.md) |
| LatencyBudgetBurnSlow | critical | Gateway requests over 500ms at 6% on 30m and 2m30s | [LatencyBudgetBurnSlow.md](LatencyBudgetBurnSlow.md) |
| EdgeAvailabilityBurnFast | critical | External probe failures at 7.2% on 5m and 30s | [EdgeAvailabilityBurnFast.md](EdgeAvailabilityBurnFast.md) |
| EdgeAvailabilityBurnSlow | critical | External probe failures at 3% on 30m and 2m30s | [EdgeAvailabilityBurnSlow.md](EdgeAvailabilityBurnSlow.md) |
| TargetDown | critical | Metrics endpoint not scraped for 30s | [TargetDown.md](TargetDown.md) |
| CrashLooping | critical | Two or more process starts in 3 minutes | [CrashLooping.md](CrashLooping.md) |
| QueueBacklog | critical | Stream lag plus pending messages over 200 | [QueueBacklog.md](QueueBacklog.md) |
| EventPublishFailing | critical | Event publish failures above 0.1/s | [EventPublishFailing.md](EventPublishFailing.md) |
| QueueMessageStuck | warning | Oldest pending message older than 120s | [QueueMessageStuck.md](QueueMessageStuck.md) |
| DBPoolSaturated | warning | Pool above 90% in use with callers waiting | [DBPoolSaturated.md](DBPoolSaturated.md) |

## Services

- `gateway`: user-facing entry point. Latency SLO is measured here only.
- `auth`: session validation, backed by Redis.
- `orders`: order placement; publishes `order.placed` to the `order-events` stream.
- `inventory`: stock reservation, Postgres.
- `payments`: charges through the provider.
- `worker`: consumes the `order-events` stream (consumer group) and calls notifications.
- `notifications`: sends email through the provider.
- `provider`: external payment and email API.
- Postgres: schema-per-service data store. Redis: sessions and the `order-events` stream.

## Where to look

- Prometheus: recording rules `service:*` for ratios and rates. Use these in preference to raw counters so you compare the same window the alert uses.
- Loki: service logs as JSON. Filter by the `service` label and `level`.
- Tempo: traces from OTLP. Find a failing or slow request and read the spans.
- Ops ledger (`ops.deploys` and flag-change records): every deploy and flag change with a timestamp. Check it first on every page.
- `docker ps`, `docker inspect`, `docker stats`: container state, exit codes, and resource use on the host.

## Ground rules

- Check the ops ledger before you change anything. Most incidents start with a change.
- Prefer rollback to a fix forward during an incident, if a deploy correlates with onset.
- One instance at a time. Watch the signal for a few minutes before the next change.
- Restarts of stateless services are safe. Restarts of Postgres or Redis are not, and need a confirmed cause and the incident lead's agreement.
- Every manual change goes into the incident notes with a timestamp, so it can be reverted and reviewed later.
- If you are not sure what an action does, stop and ask. The mitigations listed in each runbook are the approved set.

## Mitigation vocabulary

Each runbook refers to these action types. Use the same names when you record what you did.

| Action | Meaning |
|---|---|
| rollback | Return a service to its previous deploy |
| restart | Restart one container or instance |
| set_flag | Change a feature flag |
| kill_db_session | Terminate one database session |
| create_index | Build an index online after review |
| raise_cpu_limit | Raise a container's CPU limit |
| raise_fd_limit | Raise a container's open-file limit |
| stop_container | Stop a container that is not needed for the user path |
| restore_dns | Restore a DNS record to its known good value |
| reconnect_network | Reattach a container to its network |
| clean_disk | Remove rotated logs and caches |
| rotate_cert | Replace a certificate after verification |
| move_to_dlq | Move a confirmed poison message to the dead-letter queue |
| delete_keys | Delete keys from Redis (owner approval required) |
| scale | Change the number of instances of a service |
