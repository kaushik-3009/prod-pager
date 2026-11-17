# ADR-0002: SLO burn-rate alerts with time compressed 12x

Status: Accepted (2026-11-05)

## Context
Alerts are the agent's trigger, so their design decides what each incident looks
like. The standard multi-window, multi-burn-rate construction pages on a 14.4x
burn over 1 h and 5 m, or 6x over 6 h and 30 m. A partial fault can take an hour
to page, and 100+ incidents at that pace do not fit on one laptop.

## Decision
Keep the alert structure and divide all windows by 12:

| Production window | Lab window | Burn threshold |
|---|---|---|
| long 1 h / short 5 m | long 5 m / short 30 s | 14.4x (page) |
| long 6 h / short 30 m | long 30 m / short 2.5 m | 6x (page) |

SLOs:
- **Availability:** 99.5% non-5xx on gateway routes and on each internal
  service. The 14.4x threshold is a 7.2% error ratio.
- **Latency:** 99% of gateway requests under 500 ms, from histogram buckets.
  The 14.4x threshold is 14.4% of requests slower than 500 ms.
- **Queue:** `order-events` pending above 200 for 1 m (a symptom alert).
- **Target down:** `up == 0` for 30 s.

Scrape and rule evaluation intervals are 5 s. `rate()` windows are at least 6x
the scrape interval. The compression factor is one constant in the rule generator.

## Consequences
- Short windows are noisy at a few requests per second. A minimum-traffic guard
  (`sum(rate(requests[5m])) > 0.5`), `for: 15s` and the pre-injection health
  gate limit this.
- Detection latency is a property of the lab alerting, not of the agent, and does
  not transfer to production.
- A single fault fires alerts on several services. Finding the origin among
  them is the agent's job.

Evidence: rule tests in E6; alert path in E4.
