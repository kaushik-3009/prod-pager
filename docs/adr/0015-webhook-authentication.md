# ADR-0015: Authenticated webhooks for `pager serve`

Status: Accepted (2026-11-19)

## Context
`pager serve` starts paid investigations and holds incident reports. With no
authentication, anyone who can reach its port can make it spend money or read
reports. Alerting tools differ in what they can send: Alertmanager and Grafana
can set an Authorization header, Opsgenie and Datadog only custom headers, and
PagerDuty signs each body with a per-webhook secret.

## Decision
- One optional shared token (`server.token_env`), accepted as
  `Authorization: Bearer <token>` or `X-Pager-Token: <token>`, compared in
  constant time. It also guards `GET /reports/<id>`.
- PagerDuty requests are checked by signature instead
  (`X-PagerDuty-Signature`, HMAC-SHA256 of the raw body, any of several `v1=`
  values during secret rotation) when `server.pagerduty_secret_env` is set.
- The config is refused if `server.host` is not localhost and no token is set,
  so exposing the server needs a deliberate choice.

## Consequences
- Links to reports in chat messages need the token to open while one is set.
  Running behind an authenticating proxy is the alternative for browser access.
- Localhost-only use stays zero-config, as in the lab.
