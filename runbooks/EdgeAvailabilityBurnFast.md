# EdgeAvailabilityBurnFast

## What it means
A synthetic probe that calls the service from outside is failing. This measures the same availability SLO (99.5%) as the server-side alert, but it measures it from the user's side of the network. The page fires when the probe failure ratio is at 14.4 x 0.5% = 7.2% on both windows:

- `service:edge_probe_error_ratio:rate5m > 0.072`
- `service:edge_probe_error_ratio:rate30s > 0.072`

The condition must hold for 15s. There is no traffic guard, because the probe runs whether or not users are active. `probe_success{job="edge-probe"}` is the raw signal.

## Impact
- Real users are probably failing to reach the service. The probe has no retries, so a failed probe is a failed request from outside.
- This alert catches failures that never reach the application. Server-side error metrics can look clean during these failures, so do not wait for them to change.
- If the failing service is `gateway`, every external user is affected.

## First 5 minutes
1. Acknowledge and check the `service` label on the alert.
2. Check whether the server side agrees: `service:http_error_ratio:rate5m` and `sum by (service) (rate(http_server_requests_total[1m]))`. If the server sees no traffic at all while probes fail, the problem is on the path, not in the app.
3. Check the probe itself. Are other external checks from the same probe host succeeding? If nothing external works from the probe host, the probe host has lost its network, and the alert is a probe-side problem.
4. Check the ops ledger for DNS, certificate, load balancer, or gateway config changes and deploys in the last hour.
5. Note in the channel whether server-side metrics show errors, which tells you where to look next.

## Diagnosis
Find the stage where the probe fails. Use the probe's own metrics if it exports them (for example `probe_dns_lookup_time_seconds`, `probe_ssl_earliest_cert_expiry`, `probe_http_status_code`). Otherwise read the probe logs.

1. **DNS.** The probe cannot resolve the name. Look for `no such host` or a DNS timeout in the probe logs. A changed or removed record in the ops ledger is the usual cause.
2. **Certificate.** TLS handshake failures, `x509` errors, or a certificate that has expired. Check the certificate expiry on the public name.
3. **Network path.** TCP connection timeouts or resets to the public address. Check the load balancer or firewall rule changes in the ledger, and whether the gateway's listening port is still open.
4. **Gateway wedged.** The connection succeeds, but the response is slow or missing. Check the gateway container state with `docker inspect` and its logs.
5. **HTTP status.** The probe receives 5xx from the gateway. This is the case where server metrics should also show errors, so use ErrorBudgetBurnFast's diagnosis.
6. **The probe host.** Check the probe's own CPU, memory, and network. A broken probe produces a failure that looks like an outage.

## Safe mitigations
- **restore_dns** if a record was changed or removed and the correct value is known from the ledger or the previous config.
- **rotate_cert** if the certificate has expired or the chain is broken, after checking the replacement is valid for the name.
- **reconnect_network** for the probe host or the gateway container if its network attachment was lost.
- **restart** the gateway instance that is wedged, one instance at a time, if the other instances are serving correctly.
- **rollback** the most recent gateway or edge config deploy if it correlates with onset.

## Do NOT
- Do not restart the gateway if the server side is healthy and the probe is failing at DNS or TLS. A restart will not fix those.
- Do not rotate a certificate without verifying the new one serves the right name and chain. A bad cert takes the site down completely.
- Do not change DNS records based on a guess. Use the last known good value from the ledger.
- Do not assume the service is down because the probe is. Confirm from a second vantage point or from server metrics first.
- Do not disable the probe to stop the alert. It is the only signal for this class of failure.

## After recovery
Confirm the probe has been succeeding for 10 minutes and that server-side metrics show normal traffic. Record which stage failed (DNS, TLS, network, or the app), because that decides which check to add to the runbook next time.
