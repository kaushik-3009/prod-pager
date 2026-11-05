# ADR-0003: Redis Streams as the message queue

- Status: Accepted (2026-11-05)

## Context
The brief needs a queue between orders and the async worker. That queue must
support faults such as poison-pill messages, consumer stalls and backlog growth.
Candidates were RabbitMQ (~120–150 MB idle with the Erlang VM), NATS JetStream
(~20 MB), Kafka/Redpanda (≥ 300 MB), and Redis Streams (Redis is already deployed).

## Decision
Use Redis Streams (`order-events`) with a consumer group (`workers`), explicit
`XACK`, and a pending-entries list (PEL).

## Why it's good enough for the faults we need
- **At-least-once delivery.** Messages stay in the PEL until acked. A crashing
  consumer re-reads them via `XAUTOCLAIM` after an idle timeout, which is exactly
  the loop a poison pill exploits.
- **Lag is observable.** We export `queue_pending_messages` (`XPENDING` count) and
  `queue_stream_length`. That lets us alert on lag for consumer stalls.
- **DLQ is a pattern, not a feature.** After N deliveries (`times_delivered` from
  `XPENDING`), the worker moves the message to `order-events-dlq`. This is off by
  default so the poison-pill fault behaves badly. The remediation is enabling it,
  or moving the message by hand.

## Tradeoffs
- **Coupling.** The cache and the queue share one Redis. A Redis outage
  (fault #13) takes out both. That is a realistic shared-fate failure, and it
  gives the agent a discrimination problem. It also means the "restart redis"
  remediation has a large blast radius. That is useful for the harmful-action
  metric.
- **Durability.** Redis with no AOF loses messages on restart. That's accepted
  because the benchmark doesn't score data loss. Noted as a limitation.
- **No broker-side routing.** Not needed with one topic.

## Interview defence
"I picked the queue for the failure semantics I wanted to test, not the throughput.
Redis Streams gives at-least-once delivery, a visible pending list and redelivery
counts. That's everything a poison-pill or consumer-stall scenario needs, at zero
extra memory. The shared-fate risk with the cache is a deliberate scenario, and I
can explain it rather than hide it."
