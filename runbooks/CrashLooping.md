# CrashLooping

## What it means
A service process has started at least twice in the last 3 minutes. The rule is `changes(process_start_time_seconds{job="sut"}[3m]) >= 2`. One restart can be a normal deploy or a planned recreate, so the threshold is two. Two or more starts in three minutes means the process is exiting and being restarted by its supervisor.

The `service` label tells you which one. The value in the description is the number of restarts seen in the window.

## Impact
- Each restart drops in-flight requests and connections. Clients see resets and 5xx responses while it is down.
- Startup work runs again on every restart. Migrations, cache warm-up, and stream consumer claims can run in a loop and cause side effects or contention.
- A crash-looping worker repeatedly claims and releases messages, which can strand them or make them look stuck (see QueueMessageStuck).

## First 5 minutes
1. Acknowledge and note the `service` label and the restart count.
2. Check the container: `docker inspect <container>` for `RestartCount`, `State.ExitCode`, and `State.OOMKilled`. This takes under a minute and tells you the category of the failure.
3. Read the last logs before the most recent exit: `docker logs --tail 200 <container>`.
4. Check the ops ledger for a deploy, config change, or flag change in the last hour. Most crash loops start within minutes of one.
5. If a deploy is in the window, decide now whether to roll back. Do not wait to finish the diagnosis if the user impact is clear.
6. Post the exit code and the last error line in the channel.

## Diagnosis
1. **Recent deploy.** Compare the first restart with the deploy time in the ledger. A crash that starts right after a deploy is the strongest signal.
2. **Config or secret.** The log shows a parse error, a missing environment variable, or a secret that cannot be read. This follows a config change, not a code change.
3. **OOM.** `OOMKilled: true`, or the process is killed with no log line. Memory use is at or over the container limit, often right after startup or under the first load.
4. **Dependency at startup.** The service exits when it cannot reach Postgres, Redis, or a dependency during startup. Check whether the dependency is up and reachable from the container (DNS and network).
5. **Migration or schema at startup.** A startup migration fails or finds an unexpected schema. Look for migration errors in the logs.
6. **TLS material.** A certificate or key file that is expired, missing, or malformed makes the service exit when it loads TLS. Check the file's expiry.
7. **Disk.** A full disk causes the process to fail when it writes a pid, socket, or log file at startup. Check the host and volume.
8. **File descriptor or thread limits.** Startup errors such as `too many open files` or `cannot create thread` point to resource limits.

## Safe mitigations
- **rollback** the most recent deploy of the service if the restarts began after it. This is usually the fastest fix. Do it before you start a fix forward.
- **revert** a config change that correlates with the start, using the ledger's last known good config.
- **raise_cpu_limit** or a memory limit change if the container was OOMKilled under normal startup load and the host has spare capacity.
- **clean_disk** if the disk is full. Remove only rotated logs and caches. Never remove data.
- **rotate_cert** if the TLS material has expired or is malformed.
- **restore_dns** or **reconnect_network** if the service cannot reach a dependency at startup because of name resolution or network attachment.
- **stop_container** of the crashing service if it is generating side effects on each restart (for example repeatedly claiming messages), and the user path can run without it for the time being.

## Do NOT
- Do not let the loop run while you investigate. If it is stranding messages or running migrations on each start, stop it first.
- Do not patch the code on the host or edit the image by hand to get the service up. Use rollback or the normal deploy path.
- Do not restart Postgres or Redis because a service is crash-looping. Those are almost never the cause of a startup-only crash, and restarting them drops every other service's sessions.
- Do not delete the container before you have read its logs and state.
- Do not raise a limit beyond what the host can afford without checking the other containers on it.

## After recovery
Confirm the restart count has stopped rising for 10 minutes and that the service is passing its health checks. Record the exit code, the first error, and the change that started it.
