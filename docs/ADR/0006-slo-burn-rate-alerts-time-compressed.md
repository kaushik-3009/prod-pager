# ADR-0006: SLO alerts use multi-window burn rates with time-compressed windows

- Status: Accepted (2026-11-05)

## Context
Alerts are the agent's trigger, so their design decides what each incident looks
like. The Google SRE Workbook recommends multi-window, multi-burn-rate alerts. For
a 99.9% 30-day SLO, the page condition is a 14.4× burn over both 1 h and 5 m, plus
6× over 6 h and 30 m. With those windows a full-strength fault pages in about 2–5
minutes. A partial one can take an hour. 100+ incidents at up to an hour each is
not feasible on one laptop.

## Decision
Keep the *structure* of multi-window burn-rate alerting and compress time by a
fixed factor of **12**:

| Production window | Lab window | Burn threshold |
|---|---|---|
| long 1 h / short 5 m | long 5 m / short 30 s | 14.4× (page) |
| long 6 h / short 30 m | long 30 m / short 2.5 m | 6× (page) |

SLOs per service (lab):
- **Availability:** 99.5% non-5xx on gateway routes and on each internal service's
  server-side requests. The error budget is 0.5%, so the 14.4× threshold is a 7.2% error ratio.
- **Latency:** 99% of gateway requests < 500 ms (an SLI computed from histogram
  buckets). The 14.4× threshold means 14.4% of requests are slower than 500 ms.
- **Queue:** `order-events` pending > 200 for 1 m (a symptom alert, not an SLO
  alert. Staleness SLOs need a different construction, so this is explicit).
- **Target down:** `up == 0` for 30 s (infrastructure alert).

Scrape interval 5 s, rule evaluation 5 s. `rate()` windows are ≥ 6× the scrape interval.

## Tradeoffs
- Short windows are noisier. With 30 s short windows at low request rates (a few
  rps), a handful of errors can trip the ratio. Mitigation: a minimum-traffic
  guard (`sum(rate(requests[5m])) > 0.5`) and `for: 15s`. The health gate
  (DESIGN I4) catches the rest.
- Detection latency in the lab is not comparable to production. We report it as
  a SUT property and never as an agent metric.
- Both per-service alerts *and* gateway alerts exist. A single fault fires several
  alerts across services, as in real life. Finding the origin among the symptoms
  is the agent's job.

## Interview defence
"I kept the alert construction faithful and only scaled time. That way the agent
sees the same alert shapes it would in production (symptom-based, multi-service,
some noise), and I can run a 100-incident benchmark in hours instead of days. The
factor is a single constant in the rule generator."
