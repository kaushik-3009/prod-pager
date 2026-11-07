# EventPublishFailing

## What it means
A service is failing to publish order events to the `order-events` Redis stream. The rule is `sum by (service) (rate(queue_publish_failures_total[1m])) > 0.1`, which is more than one failed publish every 10 seconds, sustained for 30s. The `service` label tells you which publisher. In this system that is normally `orders`.

## Impact
- This is serious. Orders are committed in Postgres, but the `order.placed` event is not reaching the stream. Downstream work does not happen: the worker never sees the event, so notifications are not sent.
- The loss is silent to users. Orders look successful, but confirmation emails do not arrive.
- Every failed publish during this window must be reconciled later. Do not assume the events will be replayed automatically.

## First 5 minutes
1. Acknowledge and note the service and the failure rate.
2. Check Redis from the publisher's point of view. From the orders container, run a ping against the stream's Redis. If it fails, the problem is connectivity or Redis itself.
3. Check the orders logs for the error type. Connection errors, authentication errors, and out-of-memory errors each point to a different cause.
4. Check the ops ledger for an orders deploy, a config change to the Redis address or credentials, or a flag change in the last hour.
5. Decide whether to stop taking new orders. This is a product decision. Ask the incident lead if the failure is not clearing within 10 minutes.
6. Post the error type and the time it started in the channel.

## Diagnosis
1. **Redis unreachable from orders.** Connection refused or timeouts from the orders container, while the Redis container is healthy. Check the network attachment and the name resolution for the Redis host.
2. **Authentication.** Logs with `NOAUTH` or `WRONGPASS`. A rotated password or a config change that did not reach the orders container is the usual cause.
3. **Redis out of memory.** Logs with `OOM command not allowed`. Redis is at its memory limit and refusing writes. Check Redis memory use and the stream length.
4. **Stream or key change.** A deploy that changed the stream name or the event format can make publishes fail. Compare the stream name in the config with the ledger.
5. **Redis itself failing.** Redis container restarting, or its latency is very high. Check its state and logs. Do not restart it yet (see Do NOT).
6. **Orders deploy.** A deploy that changed the publish path. Compare the failure start with the deploy time.

## Safe mitigations
- **restore_dns** if the orders container cannot resolve the Redis host name, and the correct value is known.
- **reconnect_network** for the orders container if its network attachment to Redis was lost.
- **rollback** the orders deploy if the failures began with it.
- **restart** the orders instances after the connectivity or credential fix is in place, so they pick up new config. Restart one at a time.
- **set_flag** only if a flag exists that the owners have documented as the way to stop publishing safely. Do not improvise one.

## Do NOT
- Do not use delete_keys on the stream to free memory without the owner's approval. You will destroy events that have not been consumed.
- Do not restart Redis as a first step. It holds the stream and the sessions, and a restart drops both.
- Do not restart Postgres.
- Do not mark orders as complete and move on until the events are reconciled.

## After recovery
Confirm `rate(queue_publish_failures_total[1m])` is zero for 10 minutes. Then reconcile: compare orders committed during the failure window with the `order.placed` events that reached the stream, and hand the missing list to the owners for replay. Record the cause and the window.
