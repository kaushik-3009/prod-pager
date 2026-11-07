# DBPoolSaturated

## What it means
A service is using nearly all of its database connection pool, and callers are waiting for connections. The rule is `(db_pool_acquired_conns / db_pool_max_conns) > 0.9` and `rate(db_pool_empty_acquire_total[1m]) > 1` for 30s. In plain terms: more than 90% of the connections are in use, and requests are arriving at the pool faster than connections are being returned, so some callers have to wait. The `service` label tells you which pool.

## Impact
- Requests that need the database wait for a free connection. Those waits add latency, and when they exceed the pool timeout they fail with errors.
- Saturation in one service can affect others, because every service shares the same Postgres server and its connection limit.
- Pool saturation is often the first visible sign of a slow query or a lock, so it is a useful early warning for LatencyBudgetBurn alerts.

## First 5 minutes
1. Acknowledge and note the service and how close the pool is to its maximum.
2. Look at the database sessions for that service: `pg_stat_activity` filtered by application name or user. Count sessions by `state`.
3. Look for `idle in transaction` sessions and long-running queries. These are the most common cause of saturation.
4. Check whether the number of sessions across all services is near Postgres's `max_connections`.
5. Check the ops ledger for a deploy or config change that touched the pool size or the code that opens transactions in the last hour.
6. Post the session count by state in the channel.

## Diagnosis
1. **Leaked transactions.** Many sessions in `idle in transaction`. The application opened a transaction and did not commit or roll back, usually after an error path or a slow call inside a transaction.
2. **Slow queries holding connections.** Sessions with a long `query_start` that are `active`. The pool is full because each connection is busy for a long time. Check the query text and whether a plan changed.
3. **Lock waits.** Sessions with `wait_event_type = 'Lock'`. One session holds a lock and others queue behind it. Find the blocker with `pg_blocking_pids()`.
4. **Traffic growth.** The request rate on this service rose beyond what the pool can serve. Compare request rate with the time saturation started.
5. **Pool config change.** A deploy or config change lowered the pool maximum, or changed how many instances share it. Compare with the ledger.
6. **Connection leak in the application.** Connections are acquired and not returned on some code path, so the pool empties over time. Look for a steady climb in acquired connections that does not fall with load.
7. **Another service saturating Postgres.** Total connections from all services are near `max_connections`, so this pool cannot get new connections even when it wants them.

## Safe mitigations
- **kill_db_session** for an `idle in transaction` session or a lock holder that has been open for a long time, after you have confirmed which service owns it. Start with the oldest.
- **kill_db_session** for a long-running query that is clearly stuck, after confirming it is not a migration or a batch job someone is running on purpose.
- **restart** the service instance that shows a connection leak (acquired connections climbing while load is flat). Restart one instance at a time, and check the pool drops afterward.
- **rollback** the deploy if the saturation started with it and the code path is the cause.
- **create_index** for a confirmed slow query whose plan changed, built online and reviewed.
- **scale** the service out only if the database has connection headroom. Otherwise more instances make the problem worse.

## Do NOT
- Do not restart Postgres to clear idle sessions. It drops every connection, including healthy ones, and the cause often comes back.
- Do not raise the pool maximum above Postgres's connection limit, or raise it without checking the total across services. This pushes the database into refusing connections for everyone.
- Do not kill sessions you have not identified. Migrations, backups, and reporting jobs look like long-running queries and may be running on purpose.
- Do not restart Redis. It is not part of this pool.
- Do not kill a lock holder without checking what it is doing. Killing a transaction mid-write can leave data inconsistent if the application does not handle the error.

## After recovery
Confirm `db_pool_acquired_conns / db_pool_max_conns` is back under 0.7 and that no session has been `idle in transaction` for more than a minute. Record the cause and which session was killed, if any, and open a follow-up for the leaked transaction or slow query so it is fixed in code.
