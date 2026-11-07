# QueueBacklog

## What it means
Messages on the `order-events` stream are piling up faster than the workers group consumes them. The rule is `(queue_consumer_lag + queue_pending_messages) > 200` for 1 minute. `queue_consumer_lag` counts messages not yet delivered to the group, and `queue_pending_messages` counts messages delivered but not yet acknowledged. The alert value is the sum.

## Impact
- Order events are delayed. Notifications (order confirmations and emails) are late, in proportion to the backlog.
- If the backlog keeps growing, memory and disk use in Redis grow with it. A Redis that runs out of memory can start refusing writes, which becomes EventPublishFailing.
- Downstream systems that depend on timely events, such as inventory updates, may show stale state.

## First 5 minutes
1. Acknowledge and note the backlog value and the trend. Is it rising, flat, or falling?
2. Check the worker is running: `docker ps --filter name=worker` and its restart count. If the worker is down or crash-looping, see TargetDown or CrashLooping.
3. Check the consumer group. A growing `queue_consumer_lag` means the workers are not reading. A growing `queue_pending_messages` means they read but did not acknowledge.
4. Check the publish rate on the orders side. A spike in orders explains a backlog even when workers are healthy.
5. Check the ops ledger for deploys and flag changes in the last hour.
6. Post the trend and whether the workers are consuming in the channel.

## Diagnosis
1. **Workers not running.** The worker is down, stuck, or crash-looping. Check logs and container state.
2. **Workers blocked on a downstream call.** A worker that calls notifications and waits for the provider slows to the speed of the slowest call. Check the notifications and provider latency in traces.
3. **Workers blocked on the database.** Worker sessions waiting on locks, or the pool is saturated. Check `pg_stat_activity` and DBPoolSaturated.
4. **Pending messages growing.** Workers read messages but do not acknowledge them. This happens when the handler errors or hangs on each message, or when a worker dies mid-handle. Check worker error logs.
5. **Traffic spike.** The publish rate rose beyond the worker capacity. Compare the order rate with the time the backlog began.
6. **Worker code change.** A deploy that slowed the handler or broke acknowledgement. Compare the consumption rate before and after the deploy in the ledger.
7. **Stuck single message.** One message that never completes holds up the group in some setups. See QueueMessageStuck.

## Safe mitigations
- **restart** a single worker instance that is stuck with no progress. Pending messages are reclaimed by the group, so no messages are lost, but confirm the restart with the logs.
- **scale** the worker count up if the workers are healthy and the backlog is from load. Check the database and provider can take the extra load first.
- **rollback** the worker deploy if the consumption rate dropped right after it.
- **kill_db_session** for a session that is holding locks and blocking worker writes, after identifying its owner.
- **stop_container** of a non-essential job that is competing with the workers for the database or Redis, if it is not required for the user path.
- **raise_cpu_limit** if the workers are CPU-throttled at their limit.

## Do NOT
- Do not trim, delete, or recreate the stream to clear the backlog. You will lose order events and their notifications.
- Do not use delete_keys on the stream or on the consumer group. Acknowledging or deleting pending entries by hand drops notifications.
- Do not restart Redis to clear a backlog. Redis holds the stream, and a restart can lose recent data depending on its persistence.
- Do not scale workers up against a database that is already saturated. More workers make the saturation worse.

## After recovery
Watch `queue_consumer_lag + queue_pending_messages` until it is back near zero, and confirm the notification queue has caught up. Check that any order events delayed past their expected delivery time are handled, and record the cause.
