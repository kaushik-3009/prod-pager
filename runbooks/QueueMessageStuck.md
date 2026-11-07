# QueueMessageStuck

## What it means
At least one message on the `order-events` stream has been pending (delivered but not yet acknowledged) for more than 120 seconds. The rule is `queue_oldest_pending_age_seconds > 120` for 30s. This is a warning, not a page, because one stuck message does not stop the group unless more messages pile up behind it. The description reports the age of the oldest pending message.

## Impact
- The specific order event is not processed. Its notification is delayed or missing.
- A poison message (one that always fails) can be retried over and over, using worker time and making other work slower.
- If more messages start to pend behind it, this escalates to QueueBacklog.

## First 5 minutes
1. Acknowledge and note the age reported by the alert.
2. Check whether other messages are moving. If the consumer group is still acknowledging messages, the stuck message is isolated. If it is not, see QueueBacklog.
3. Find the message ID and its delivery count from the pending list for the group. A delivery count that keeps rising means it is being retried and failing.
4. Search worker logs for that message ID or its order ID. The error will usually be there.
5. Check the ops ledger for a worker or notifications deploy in the last hour.
6. Post the message ID and the delivery count in the channel.

## Diagnosis
1. **Poison message.** The delivery count is high and the worker logs show the same error each time. Typical causes are a malformed payload, a field that is missing or the wrong type, or a reference to an order that no longer exists.
2. **Handler hanging.** The delivery count is low, but the message has been pending for a long time. The handler started and never returned, usually waiting on a downstream call. Check notifications and provider latency.
3. **Consumer died mid-handle.** The worker that held the message crashed or was restarted. The message stays pending for that consumer until it is claimed again. Check for restarts in the worker.
4. **Downstream rejects the message.** Notifications or the provider returns a permanent error for this message (for example, an invalid recipient). The worker keeps retrying a request that cannot succeed.
5. **Code change.** A worker or notifications deploy that changed how this event type is parsed or handled. Compare the first failure with the deploy time.

## Safe mitigations
- **move_to_dlq** the message after you have confirmed it is a poison message: the error is permanent, the delivery count has exceeded the retry limit, and the payload cannot be fixed by retrying. Record the message ID and the reason before you move it.
- **restart** a worker whose handler is hung, one instance at a time. Pending messages are reclaimed by the group after a restart.
- **rollback** the worker or notifications deploy if the first failure matches the deploy time and the message is not a poison message.
- **restore_dns** or **reconnect_network** if the handler cannot reach its downstream.

## Do NOT
- Do not delete the message from the stream. Once deleted it cannot be processed, and the order's notification is lost without a record.
- Do not claim and reprocess the message by hand to "unstick" it if the handler has side effects. An email or a charge may be sent twice.
- Do not move a message to the DLQ because it is slow. Only move it when it is failing permanently.
- Do not use delete_keys on the stream or the consumer group to clear the pending entry.
- Do not restart Redis for a single stuck message.

## After recovery
Confirm the message is either acknowledged or in the DLQ with a recorded reason, and that its order's notification has been sent or queued for a manual send. If the message was moved to the DLQ, open a ticket for the owner to review it, because it represents a bug or a bad input.
