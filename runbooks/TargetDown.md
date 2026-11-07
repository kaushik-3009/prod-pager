# TargetDown

## What it means
Prometheus has not been able to scrape a service's `/metrics` endpoint for 30 seconds. The rule is `up{job="sut"} == 0`. This is the alert that tells you a service is either gone, stopped, or unreachable from the monitoring side. A `TargetDown` page is always a symptom, and it can fire without any user impact if the service is still serving but its metrics port is broken.

The label `service` and `instance` on the alert tell you which target. The description reports that Prometheus failed to scrape it for 30s.

## Impact
- Once a target is down, its request metrics stop, so the error and latency alerts for that service may be blind.
- If the service is in the user path (gateway, auth, orders, payments), users may be failing.
- A down worker means order events are not being consumed, which causes backlog (see QueueBacklog).

## First 5 minutes
1. Acknowledge and note the `service` and `instance` labels.
2. Check whether the container is running: `docker ps -a --filter name=<service>`. A container in `Exited` or `Restarting` state is the answer for most cases.
3. Check whether the service is serving traffic: `sum by (service) (rate(http_server_requests_total[1m]))`. If traffic is flowing through another instance, users may not be affected.
4. Check the ops ledger for a deploy or a config change for this service in the last 30 minutes. A deploy in progress also takes a target down briefly.
5. Check whether `CrashLooping` is also firing. A crash loop explains a target that keeps disappearing.
6. Post the target name and state (running, exited, or unknown) in the channel.

## Diagnosis
1. **Container state.** `docker inspect <container>` and read `State.Status`, `State.ExitCode`, `State.OOMKilled`, and `RestartCount`. `OOMKilled: true` means memory limit. A non-zero exit code means the process failed. A `Running` container with no response means it is wedged.
2. **Last logs.** `docker logs --tail 200 <container>`. Look for the last error before the exit or the hang, for example a failed config load, a missing secret, a panic, or a dependency that refused a connection at startup.
3. **Metrics endpoint.** Check whether the service listens on its metrics port. If the process is up but the port is closed or returns errors, the metrics server has failed while the app may still be running.
4. **Network from Prometheus.** Check whether other targets on the same network are up. If every target is down, the problem is Prometheus or the network between it and the services, not the service.
5. **Host pressure.** `docker stats` and host memory. A host under memory pressure can kill or freeze containers, and the failure may be on several targets.
6. **Recent deploy or config.** A new config that changes the metrics port, or a deploy that changed the image, explains a target that stopped answering after a change.

## Safe mitigations
- **restart** a stateless service container that is wedged or has exited without a clear fix in its config. Restart one instance first and check the logs after.
- **raise_cpu_limit** or a memory limit change if the container was OOMKilled under normal load and the host has room.
- **reconnect_network** if the container is running but has lost its network attachment, so Prometheus cannot reach it.
- **rollback** the most recent deploy of the service if it changed the image or config and the target stopped right after.
- **stop_container** of a misbehaving job that is starving the host and causing the target to freeze, if that job is not part of the user path.

## Do NOT
- Do not restart Prometheus to fix a single target. The alert is correct and Prometheus is not the cause.
- Do not remove or recreate a container to "reset" it before you have read its state and logs. The logs are lost with the container.
- Do not restart Postgres or Redis because a service target is down. A dependency failure shows up in the service logs, not in the target state.
- Do not assume a down target is safe to ignore because other instances are up. Check that traffic is covered.

## After recovery
Confirm `up{job="sut", service="<svc>"}` is `1` for 5 minutes and that the service's request rate is back to its normal level. Record the exit code and the last log line in the incident notes, since that is the evidence for the root cause.
