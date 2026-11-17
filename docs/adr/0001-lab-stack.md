# ADR-0001: Lab stack: Compose, Go services, Python agent, Redis Streams, direct OTLP, HTTP/JSON

Status: Accepted (2026-11-05)

## Context
The development host is an Apple M2 with 8 GB RAM and an OrbStack VM capped near
4 GB. The benchmark runs 100+ incidents back to back. Memory pressure would add
noise to the latency signals the agent reads, so every component is chosen for
its idle footprint and for the failure modes it lets us inject.

## Decision
- **Orchestration:** Docker Compose v2 with a `mem_limit` on every container.
  A kind control plane idles at about 500-700 MB and k3d at about 350-500 MB;
  Compose adds none. The agent reaches the runtime through a small `infra`
  interface (`describe`, `restarts`, `limits`, `recent_events`), so a Kubernetes
  implementation could be added later.
- **Languages:** the system under test is one Go module and one static binary,
  with the role chosen by the `ROLE` environment variable. Each role runs as its
  own container with its own port, metrics and trace service name. The agent,
  runner, scorer and chaos CLI are Python 3 (`ruff`, `mypy --strict`).
- **Queue:** Redis Streams (`order-events`, consumer group `workers`, explicit
  `XACK`). It gives at-least-once delivery, a pending list and redelivery
  counts, which is what poison-message and consumer-stall faults need. RabbitMQ,
  NATS and Kafka cost 20-300 MB more.
- **Telemetry:** services export traces and logs by OTLP/HTTP straight to Tempo
  and Loki, with no collector or log shipper. Metrics are scraped by Prometheus,
  so `up == 0` is itself a signal.
- **Service calls:** HTTP/1.1 with JSON. Each client has a timeout, a retry
  policy and otelhttp instrumentation.

## Consequences
- Kubernetes-only behaviours (CrashLoopBackOff semantics, eviction, readiness
  gates, HPA) are approximated by restart counts, OOMKilled and cgroup limits.
  "Rollback" means recreating a container at the previous image and config from
  the `ops.deploys` ledger.
- Services share one binary, so a bug in common middleware affects all of them.
- The cache and the queue share one Redis, so a Redis outage takes out both.
  This is a deliberate shared-fate fault. Redis runs without AOF, so a restart
  loses messages; the benchmark does not score data loss.
- With no collector there is no telemetry buffering. If Loki is down, logs are
  dropped, and the agent must report "logs unavailable".
- Loki keeps only `service_name` as an indexed label.
- HTTP/JSON means agent behaviour on gRPC-specific failures is untested.

Evidence: idle and loaded memory in E1 and E2.
