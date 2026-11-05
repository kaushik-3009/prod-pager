# ADR-0005: HTTP/JSON between services, not gRPC

- Status: Accepted (2026-11-05)

## Context
The brief allows HTTP or gRPC. gRPC adds protobuf codegen (`protoc` + plugins) to
the toolchain. Its failure semantics are also less visible in the signals the agent
reads. Status codes are folded into `grpc-status`, and HTTP/2 connection reuse
hides per-request connection problems.

## Decision
Services talk HTTP/1.1 with JSON. Each client has an explicit timeout, a
configurable retry policy (count, backoff, jitter), and otelhttp instrumentation.

## Consequences
- Retry storms (fault #11) and timeouts are explicit, configurable and visible in
  metrics (`http_client_requests_total{peer,code}`, `http_client_retries_total`).
- The agent sees standard HTTP status codes in logs, metrics and traces.
- We give up streaming RPCs and schema enforcement, neither of which this benchmark needs.
- Limitation: agent behavior on gRPC-specific failures (deadline propagation,
  `UNAVAILABLE` vs `DEADLINE_EXCEEDED`) is untested.
