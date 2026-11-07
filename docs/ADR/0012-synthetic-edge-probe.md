# ADR-0012: Add a synthetic edge probe as a second availability signal

- Status: Accepted (2026-11-06, between M2 and M3)

## Context
In detect-n4 (EVIDENCE E7), gateway-fd-limit paged on 0 of 3 valid incidents.
k6 saw EOFs and refused connections at the gateway, but the gateway's own RED
metrics showed a 0.7% error ratio. A request that fails in `accept()` (out of
file descriptors) never reaches a handler, so no server-side counter records it.
`up` flapped instead of staying at 0, so TargetDown's `for: 30s` never completed.

This is a gap in what the alerts can see, not a threshold problem. ADR-0011 rules
out tuning thresholds to known faults. It does not rule out adding a signal that
a real production setup would have.

## Options
| Option | Sees accept/connection failures | Cost | Realism |
|---|---|---|---|
| Lower TargetDown `for:` | Sometimes (flapping) | none | Tuning to the answer key (ADR-0011) |
| SLO on k6's client-side metrics | Yes | none extra | k6 is the load generator, which production doesn't have |
| Blackbox exporter probing the front door | Yes | ~8 MB RSS, one container | Standard (synthetic monitoring / LB health checks) |

## Decision
Run a blackbox exporter that probes `gateway /healthz` every 5 s from outside the
process. The availability SLO stays the same (99.5%) with a second SLI on top:
`1 - avg_over_time(probe_success[w])`. That SLI gets the same multi-window burn
alerts (EdgeAvailabilityBurnFast/Slow: 14.4× and 6× budget, the same windows as
ADR-0006). promtool tests cover a 25% probe failure (pages) and a single failed
probe in 10 minutes (stays silent).

## Consequences
- gateway-fd-limit is detectable. The rerun is in EVIDENCE E8.
- The probe covers the gateway only, since it is the only service users reach
  directly. Internal services are still observed from the server side.
- Probes are uniform and low-volume (12/min). One failure moves the 30 s window
  to 16.7%, so the fast alert also requires the 5 m window to agree, which
  guards against one-off blips.
- The new alert can fire for other gateway faults too. Earlier detection results
  (E7) predate it.

## Interview defence
"My SLIs were all server-side, so a front door that couldn't accept connections
looked healthy to them. Users were failing while the metrics read 0.7% errors.
Lowering a timer would have made that one fault page in my lab. A synthetic
probe is what catches it in real life, so that's what I added: the same SLO
measured from outside."
