# EdgeAvailabilityBurnSlow

## What it means
The external synthetic probe has been failing intermittently for a while. This is the slow-burn version of EdgeAvailabilityBurnFast. It fires when the probe failure ratio exceeds 6 x 0.5% = 3% on both windows:

- `service:edge_probe_error_ratio:rate30m > 0.03`
- `service:edge_probe_error_ratio:rate2m30s > 0.03`

The condition must hold for 30s. At 3%, about one probe in thirty fails. That is enough to spend the monthly budget in days, and it is often the early sign of a flaky network path, a certificate problem, or a gateway that sometimes stops responding.

## Impact
- A small but steady share of external requests are failing. Users see occasional errors that are hard to reproduce.
- Server-side metrics may look almost clean, because the failures happen before or outside the application.
- A slow edge failure can become a full outage when a certificate expires or a DNS record changes, so do not leave it open overnight without a plan.

## First 5 minutes
1. Acknowledge and note the `service` label.
2. Look at the shape with `service:edge_probe_error_ratio:rate30m` and `service:edge_probe_error_ratio:rate5m`. A recent start points to a change. A flat intermittent rate points to the network path or the probe.
3. Check the probe's own health. Other external checks from the same probe host should succeed. If they fail too, suspect the probe.
4. Check the server side: `service:http_error_ratio:rate30m`. If the server is clean, the failures are happening before the app.
5. Check the ops ledger for changes to DNS, certificates, load balancers, and gateway config in the last 2 hours.
6. Post in the channel that this is an edge slow burn, with the start time if known.

## Diagnosis
1. **Probe-side problem.** The probe host has its own network or DNS issues. Check whether the failures are from one probe location or all of them.
2. **DNS flakiness.** Intermittent `no such host` or timeouts in probe logs, often from one resolver. Check the record TTLs and recent DNS changes.
3. **Certificate.** Check the expiry and whether a renewal failed. Intermittent TLS errors can come from one of several certificates served behind the same name.
4. **Load balancer or network path.** Intermittent TCP resets or timeouts to one backend. Check whether one instance behind the balancer is unhealthy but still in rotation.
5. **One gateway instance.** A single bad instance returns errors for a share of requests. Compare probe results with the instance that served them if the logs show it.
6. **Connection limits at the edge.** Look for `too many open files` or connection limit messages on the gateway, which show up as intermittent refusals.

## Safe mitigations
- **restore_dns** if a record change in the ledger matches the start time.
- **rotate_cert** if a renewal failed and the replacement has been checked.
- **reconnect_network** for an instance or the probe host that has lost network attachment.
- **restart** the one gateway instance that is misbehaving, one at a time. Confirm it is the bad one first.
- **raise_fd_limit** if the gateway is hitting its open-file limit under load.
- **rollback** a gateway or edge config change that correlates with the start.

## Do NOT
- Do not restart the whole gateway tier. If only one instance is bad, the others are serving users.
- Do not change DNS or certificates without a verified last-known-good value.
- Do not drop the probe frequency to lower the failure rate. That hides the problem.
- Do not ignore it because server metrics look fine. This class of failure is only visible from outside.

## After recovery
Watch `service:edge_probe_error_ratio:rate30m` until it is under 0.5%, which can take a while. Record which stage failed, and open a follow-up for any manual change so it is tracked.
