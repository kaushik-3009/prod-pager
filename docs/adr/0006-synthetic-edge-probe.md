# ADR-0006: Synthetic edge probe as a second availability signal

Status: Accepted (2026-11-06)

## Context
In the first n=4 sweep, `gateway-fd-limit` paged on 0 of 3 valid incidents (E7).
k6 saw EOFs and refused connections, but the gateway's own metrics showed a 0.7%
error ratio: a request that fails in `accept()` never reaches a handler, so no
server-side counter sees it. `up` flapped rather than staying at 0, so
TargetDown's `for: 30s` never completed. No threshold could catch this,
because the failures were missing from the data. ADR-0005 rules out tuning
thresholds; adding a signal that production setups also have is allowed.

## Options
| Option | Sees accept failures | Cost |
|---|---|---|
| Lower TargetDown `for:` | sometimes | none; tunes to the answer key |
| SLO on k6 client metrics | yes | k6 is the load generator, which production lacks |
| Blackbox exporter probing the gateway | yes | about 8 MB, one container |

## Decision
Run a blackbox exporter that probes `gateway /healthz` every 5 s from outside the
process. The 99.5% availability SLO gets a second SLI,
`1 - avg_over_time(probe_success[w])`, with the same burn alerts
(EdgeAvailabilityBurnFast/Slow, 14.4x and 6x, windows from ADR-0002). promtool
tests cover a 25% probe failure (pages) and one failed probe in 10 minutes
(silent).

## Consequences
- `gateway-fd-limit` became detectable: 4 of 4 after the probe (E8).
- The probe covers the gateway only. Internal services stay server-side.
- One failed probe moves the 30 s window to 16.7%, so the fast alert also
  requires the 5 m window to agree.
- The alert can fire for other gateway faults. For example the first alert for
  `provider-slow` changed (E9). Results from before the probe (E7) are not
  directly comparable.
