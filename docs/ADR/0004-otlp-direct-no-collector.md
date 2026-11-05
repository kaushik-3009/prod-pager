# ADR-0004: Services export OTLP directly to Tempo and Loki (no OTel Collector, no Promtail)

- Status: Accepted (2026-11-05)

## Context
We need traces in Tempo, logs in Loki with `trace_id` correlation, and metrics in
Prometheus. The standard production topology is SDK → OpenTelemetry Collector →
backends, with logs shipped by Promtail or Alloy reading container stdout. That
adds a collector (~60–100 MB) and a log shipper (~50–80 MB) that needs the Docker
socket. Docker log discovery under OrbStack is also another moving part.

## Decision
- **Traces:** OTel Go SDK → OTLP/HTTP → Tempo (`:4318`).
- **Logs:** Go `slog` → `otelslog` bridge → OTLP/HTTP → Loki's native OTLP endpoint
  (`/otlp`, Loki ≥ 3.0). Each record carries `trace_id`/`span_id` from the request
  context. Logs also go to stdout as JSON, so `docker logs` still works.
- **Metrics:** Prometheus pull from `/metrics`, with `client_golang`. We use pull
  rather than OTLP push so that "target down" (`up == 0`) is a first-class signal.
  The scrape itself is a health check.

## Tradeoffs
- **No central buffering or retry.** If Loki is down, the SDK's batch processor
  drops logs after its queue fills. Production would have a collector with a
  persistent queue. Here, loss of telemetry during a backend outage is itself a
  failure mode the agent must report ("logs unavailable") (DESIGN §7).
- **Config is spread out.** Endpoints come from standard `OTEL_EXPORTER_OTLP_*`
  env vars per container. Switching to a collector later is a config change, not a
  code change.
- **Loki's OTLP ingestion maps resource attributes to labels.** We keep only
  `service_name` as an indexed label (low cardinality). Everything else is
  structured metadata.

## Interview defence
"The collector exists for fan-out, buffering, tail sampling and redaction. In a
single-host lab I have none of those needs, and I'm memory-bound. The SDK speaks
the same protocol, so adding a collector later only changes the endpoint, not the
code. I kept Prometheus pull deliberately because the scrape doubles as a liveness
probe."
