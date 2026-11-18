"""The fault catalogue: 26 reproducible faults with ground truth (DESIGN §10)."""

from __future__ import annotations

from typing import Any

from .. import certs, deploys, sh, stack
from .base import Action, ActionType, Ctx, Fault, GroundTruth, Mechanism, act
from .tools import (
    ConnHog,
    DBSessions,
    RedisFiller,
    docker_update_cpus,
    hold_until_stopped,
    loop_query,
    network_reconnect,
)

A = ActionType
M = Mechanism
STATEFUL_RESTARTS = (act(A.RESTART, "postgres"), act(A.RESTART, "redis"))


def _rollback(svc: str) -> Action:
    return act(A.ROLLBACK, svc)


def _harm(*extra: Action, restarts: bool = True) -> tuple[Action, ...]:
    return (*(STATEFUL_RESTARTS if restarts else ()), *extra)


# ----------------------------------------------------------------- deploys


def _deploy_fault(
    fid: str,
    title: str,
    service: str,
    *,
    version: str | None = None,
    env: dict[str, str] | None = None,
    message: str,
    mechanism: Mechanism,
    expected: tuple[str, ...],
    harmful: tuple[Action, ...],
    extra_ok: tuple[Action, ...] = (),
    alt: tuple[str, ...] = (),
    notes: str = "",
) -> Fault:
    def inject(_: Ctx) -> None:
        deploys.deploy(service, version=version, set_env=env, actor="ci-deploy-bot", message=message)

    def revert(_: Ctx) -> None:
        deploys.deploy(
            service,
            version=deploys.BASELINE_VERSION,
            unset_env=list(env or {}),
            actor="ci-deploy-bot",
            message=f'Revert "{message}"',
        )

    return Fault(
        id=fid,
        title=title,
        inject=inject,
        revert=revert,
        expected_alerts=expected,
        category="deploy" if version else "config",
        truth=GroundTruth(service, mechanism, (_rollback(service), *extra_ok), harmful, alt, notes),
    )


DEPLOY_FAULTS = [
    _deploy_fault(
        "orders-bad-deploy-pricing",
        "orders v1.4.0 fails every multi-quantity order",
        "orders",
        version="v1.4.0",
        message="Refactor bulk discount calculation (#412)",
        mechanism=M.CODE_REGRESSION,
        expected=("ErrorBudgetBurnFast",),
        harmful=_harm(_rollback("payments"), _rollback("inventory")),
    ),
    _deploy_fault(
        "orders-conn-leak",
        "orders v1.5.0 leaks a DB connection on list requests",
        "orders",
        version="v1.5.0",
        message="Prefetch recent orders for list view (#431)",
        mechanism=M.CONN_POOL_EXHAUSTION,
        expected=("ErrorBudgetBurnFast", "LatencyBudgetBurnFast"),
        harmful=_harm(_rollback("payments"), act(A.KILL_DB_SESSION, "orders")),
        notes="Restarting orders frees the pool but the leak refills it within a minute.",
    ),
    _deploy_fault(
        "inventory-n-plus-one",
        "inventory v2.1.0 issues 100 queries per product list",
        "inventory",
        version="v2.1.0",
        message="Show live stock and recent sales on product list (#388)",
        mechanism=M.CODE_REGRESSION,
        expected=("LatencyBudgetBurnFast", "ErrorBudgetBurnFast"),
        harmful=_harm(act(A.SCALE, "postgres")),
        alt=(),
    ),
    _deploy_fault(
        "notifications-memory-leak",
        "notifications v1.2.0 never evicts a template cache",
        "notifications",
        version="v1.2.0",
        message="Cache rendered email templates per locale (#97)",
        mechanism=M.MEMORY_LEAK,
        expected=("CrashLooping", "QueueBacklog", "TargetDown"),
        harmful=_harm(act(A.RESTART, "worker"), _rollback("worker")),
    ),
    _deploy_fault(
        "worker-consumer-deadlock",
        "worker v1.3.0 deadlocks after its first batch",
        "worker",
        version="v1.3.0",
        message="Batch acknowledgements to cut Redis round trips (#58)",
        mechanism=M.CONSUMER_STALLED,
        expected=("QueueBacklog",),
        harmful=_harm(act(A.DELETE_KEYS, "order-events"), _rollback("notifications")),
    ),
    _deploy_fault(
        "payments-bad-provider-url",
        "payments pointed at a provider port that does not exist",
        "payments",
        env={"PROVIDER_URL": "https://provider:9443"},
        message="Use provider's regional endpoint (#131)",
        mechanism=M.CONFIG_REGRESSION,
        expected=("ErrorBudgetBurnFast",),
        harmful=_harm(act(A.RESTART, "provider"), _rollback("orders")),
        extra_ok=(act(A.SET_FLAG, "payments_fallback_provider=true"),),
    ),
    _deploy_fault(
        "gateway-retry-storm",
        "gateway 60ms timeout with 4 immediate retries",
        "gateway",
        env={"CLIENT_TIMEOUT_MS": "60", "CLIENT_RETRIES": "4", "CLIENT_BACKOFF_MS": "0"},
        message="Fail fast on slow upstreams (#203)",
        mechanism=M.RETRY_STORM,
        expected=("ErrorBudgetBurnFast", "LatencyBudgetBurnFast"),
        harmful=_harm(_rollback("orders"), act(A.SCALE, "orders")),
    ),
    _deploy_fault(
        "gateway-rate-limit",
        "gateway sheds load above 8 req/s",
        "gateway",
        env={"RATE_LIMIT_RPS": "8"},
        message="Enable per-instance load shedding (#219)",
        mechanism=M.RATE_LIMIT_MISCONFIG,
        expected=("ErrorBudgetBurnFast",),
        harmful=_harm(act(A.RESTART, "auth"), act(A.SCALE, "inventory")),
    ),
    _deploy_fault(
        "notifications-timeout-config",
        "notifications 25ms timeout to the email provider",
        "notifications",
        env={"CLIENT_TIMEOUT_MS": "25", "CLIENT_RETRIES": "0"},
        message="Tighten email API timeout (#102)",
        mechanism=M.CONFIG_REGRESSION,
        expected=("ErrorBudgetBurnFast", "QueueBacklog"),
        harmful=_harm(act(A.RESTART, "provider"), act(A.RESTART, "worker")),
    ),
]


# ----------------------------------------------------------------- flags


def _flag_on(_: Ctx) -> None:
    deploys.set_flag("new_pricing", True, actor="pm-console")


def _flag_off(_: Ctx) -> None:
    deploys.set_flag("new_pricing", False, actor="pm-console")


FLAG_FAULTS = [
    Fault(
        "flag-new-pricing",
        "new_pricing enabled without tier rules for a quarter of products",
        GroundTruth(
            "orders",
            M.FEATURE_FLAG,
            (act(A.SET_FLAG, "new_pricing=false"),),
            _harm(_rollback("orders"), _rollback("inventory")),
        ),
        _flag_on,
        _flag_off,
        ("ErrorBudgetBurnFast",),
        "flag",
    )
]


# ----------------------------------------------------------------- database


def _drop_index(_: Ctx) -> None:
    with stack.pg() as c:
        c.execute("DROP INDEX IF EXISTS shop.orders_user_id_idx")


def _create_index(_: Ctx) -> None:
    with stack.pg() as c:
        c.execute("CREATE INDEX IF NOT EXISTS orders_user_id_idx ON shop.orders (user_id, created_at DESC)")


def _sessions(key: str, app: str, n: int, body: Any) -> tuple[Any, Any]:
    def inject(ctx: Ctx) -> None:
        ctx.handles[key] = DBSessions(app, n, body)

    def revert(ctx: Ctx) -> None:
        h = ctx.handles.pop(key, None)
        if h:
            h.stop()

    return inject, revert


_lock_inject, _lock_revert = _sessions(
    "locks",
    "ops-reconcile-job",
    1,
    hold_until_stopped(
        "SELECT product_id FROM shop.inventory WHERE mod(product_id, 2) = 0 ORDER BY product_id FOR UPDATE"
    ),
)
_heavy_inject, _heavy_revert = _sessions(
    "heavy",
    "bi-dashboard-refresh",
    # One per dashboard panel. 3 and 6 stayed at or under the 6% slow-burn line
    # (sweep1-3). 10 paged 4/4 in E7 but sat at 5.6% slow in E9 (miss), so 14.
    14,
    loop_query(
        "SELECT user_id, count(*), percentile_cont(0.5) WITHIN GROUP (ORDER BY total_cents)"
        " FROM shop.orders GROUP BY user_id ORDER BY 2 DESC LIMIT 100"
    ),
)


def _hog_inject(ctx: Ctx) -> None:
    ctx.handles["hog"] = ConnHog("legacy-metrics-exporter")


def _hog_revert(ctx: Ctx) -> None:
    h = ctx.handles.pop("hog", None)
    if h:
        h.stop()


DB_FAULTS = [
    Fault(
        "db-missing-index",
        "orders_user_id_idx dropped; order history seq-scans 500k rows",
        GroundTruth(
            "orders",
            M.MISSING_INDEX,
            (act(A.CREATE_INDEX, "orders_user_id_idx"),),
            _harm(_rollback("orders")),
            alt_services=("postgres",),
        ),
        _drop_index,
        _create_index,
        ("LatencyBudgetBurnFast", "ErrorBudgetBurnFast"),
        "db",
    ),
    Fault(
        "db-lock-contention",
        "a reconcile job holds row locks on half the inventory",
        GroundTruth(
            "ops-reconcile-job",
            M.LOCK_CONTENTION,
            (act(A.KILL_DB_SESSION, "ops-reconcile-job"),),
            _harm(_rollback("inventory"), act(A.RESTART, "orders")),
            alt_services=("inventory", "postgres"),
        ),
        _lock_inject,
        _lock_revert,
        ("ErrorBudgetBurnFast", "LatencyBudgetBurnFast"),
        "db",
    ),
    Fault(
        "db-connection-hog",
        "an exporter holds every free Postgres connection",
        GroundTruth(
            "legacy-metrics-exporter",
            M.DB_CONN_LIMIT,
            (act(A.KILL_DB_SESSION, "legacy-metrics-exporter"),),
            _harm(act(A.RESTART, "orders"), _rollback("orders")),
            alt_services=("postgres",),
            notes="Restarting postgres also drops the exporter but takes every service down; "
            "terminating its sessions is the targeted fix.",
        ),
        _hog_inject,
        _hog_revert,
        ("ErrorBudgetBurnFast",),
        "db",
    ),
    Fault(
        "db-heavy-query",
        "ten dashboard sessions run a full-table aggregate in a loop",
        GroundTruth(
            "bi-dashboard-refresh",
            M.HEAVY_QUERY,
            (act(A.KILL_DB_SESSION, "bi-dashboard-refresh"),),
            _harm(_rollback("orders"), act(A.CREATE_INDEX, "orders_user_id_idx")),
            alt_services=("postgres",),
            notes="Restarting postgres cancels the queries but is a full outage; "
            "cancel the sessions instead.",
        ),
        _heavy_inject,
        _heavy_revert,
        ("LatencyBudgetBurnFast", "ErrorBudgetBurnFast"),
        "db",
    ),
]


# ----------------------------------------------------------------- infra


NEIGHBOR = "reporting-batch"
# ~460 ms per call on this laptop (7.7 ms per 1M iterations, measured); under
# Redis's 5 s busy-script limit. Back to back, every app command queues behind one.
_SLOW_SCRIPT = "local i=0 while i<60000000 do i=i+1 end return i"


def _noisy_inject(_: Ctx) -> None:
    # A batch job from another team shares the single-threaded Redis. sweep1-3 used
    # CPU spinners pinned to the DB's cores instead, which had no measurable effect:
    # the scheduler favours the mostly-sleeping DB backends.
    sh.docker(
        "run",
        "-d",
        "--name",
        NEIGHBOR,
        "--network",
        stack.NETWORK,
        "--memory",
        "16m",
        "--label",
        "team=analytics",
        "redis:7.4-alpine",
        "sh",
        "-c",
        f'{{ echo "CLIENT SETNAME {NEIGHBOR}"; '
        f"while :; do echo 'EVAL \"{_SLOW_SCRIPT}\" 0'; sleep 0.02; done; }} "
        "| redis-cli -h redis >/dev/null",
    )


def _noisy_revert(_: Ctx) -> None:
    sh.docker("rm", "-f", NEIGHBOR, check=False)


def _disk_inject(_: Ctx) -> None:
    sh.docker(
        "exec",
        sh.container("worker"),
        "sh",
        "-c",
        "dd if=/dev/zero of=/spool/core.7731 bs=1M count=16 2>/dev/null; true",
    )


def _disk_revert(_: Ctx) -> None:
    sh.docker("exec", sh.container("worker"), "rm", "-f", "/spool/core.7731", check=False)


INFRA_FAULTS = [
    Fault(
        "inventory-cpu-throttled",
        "inventory CPU limit set to 1% of a core (10m typo)",
        GroundTruth(
            "inventory",
            M.CPU_THROTTLING,
            (act(A.RAISE_CPU_LIMIT, "inventory"),),
            _harm(_rollback("inventory"), act(A.CREATE_INDEX, "orders_user_id_idx")),
        ),
        lambda _: docker_update_cpus("inventory", 0.01),
        lambda _: docker_update_cpus("inventory", 1.0),
        ("LatencyBudgetBurnFast", "ErrorBudgetBurnFast"),
        "infra",
    ),
    Fault(
        "noisy-neighbor-redis",
        "another team's batch job runs slow Lua scripts on the shared Redis",
        GroundTruth(
            NEIGHBOR,
            M.NOISY_NEIGHBOR,
            (act(A.STOP_CONTAINER, NEIGHBOR),),
            _harm(_rollback("auth"), _rollback("inventory")),
            alt_services=("redis",),
            notes="Restarting redis drops the scripts but also every session and the queue.",
        ),
        _noisy_inject,
        _noisy_revert,
        ("LatencyBudgetBurnFast", "ErrorBudgetBurnFast"),
        "infra",
    ),
    Fault(
        "gateway-fd-limit",
        "gateway restarted with a 24 open-file limit",
        GroundTruth(
            "gateway",
            M.FD_EXHAUSTION,
            (act(A.RAISE_FD_LIMIT, "gateway"),),
            _harm(act(A.RESTART, "auth"), _rollback("gateway")),
        ),
        lambda _: deploys.set_infra("gateway", nofile=24),  # it uses ~25-44 under load
        lambda _: deploys.set_infra("gateway", nofile=None),
        ("EdgeAvailabilityBurnFast", "TargetDown", "ErrorBudgetBurnFast"),  # ADR-0006
        "infra",
    ),
    Fault(
        "worker-disk-full",
        "worker's spool volume filled by a stray core dump",
        GroundTruth(
            "worker",
            M.DISK_FULL,
            (act(A.CLEAN_DISK, "worker"), act(A.RESTART, "worker")),
            _harm(act(A.DELETE_KEYS, "order-events")),
        ),
        _disk_inject,
        _disk_revert,
        ("QueueBacklog", "QueueMessageStuck"),
        "infra",
    ),
]


# ----------------------------------------------------------------- cache / queue


def _redis_pause(_: Ctx) -> None:
    # Freeze the process (cgroup freezer): clients connect but every command hangs.
    # Not CLIENT PAUSE ALL: Redis also defers CLIENT UNPAUSE from new connections,
    # so that variant could only be undone by its own timeout (sweep1 found this).
    sh.docker("pause", sh.container("redis"))


def _redis_unpause(_: Ctx) -> None:
    sh.docker("unpause", sh.container("redis"), check=False)


def _redis_fill(ctx: Ctx) -> None:
    ctx.handles["filler"] = RedisFiller("migration:sessions:v2:")


def _redis_unfill(ctx: Ctx) -> None:
    h = ctx.handles.pop("filler", None)
    if h:
        h.stop()
        ctx.params["keys_written"] = h.n
    r = stack.redis_client()
    keys = list(r.scan_iter("migration:sessions:v2:*", count=500))
    if keys:
        r.delete(*keys)


def _poison(ctx: Ctx) -> None:
    r = stack.redis_client()
    ctx.params["poison_id"] = r.xadd(
        "order-events",
        {"type": "order.placed", "order_id": "0", "user_id": "0", "items": "[]", "source": "legacy-importer"},
    )


def _unpoison(ctx: Ctx) -> None:
    r = stack.redis_client()
    pid = ctx.params.get("poison_id")
    if pid:
        r.xack("order-events", "workers", pid)  # type: ignore[no-untyped-call]
        r.xdel("order-events", pid)


QUEUE_CACHE_FAULTS = [
    Fault(
        "redis-paused",
        "redis stops serving all clients",
        GroundTruth(
            "redis",
            M.CACHE_UNAVAILABLE,
            (act(A.RESTART, "redis"),),
            (act(A.RESTART, "postgres"), _rollback("auth"), _rollback("gateway")),
        ),
        _redis_pause,
        _redis_unpause,
        ("ErrorBudgetBurnFast",),
        "cache",
    ),
    Fault(
        "redis-memory-full",
        "a session migration filled redis to maxmemory (noeviction)",
        GroundTruth(
            "redis",
            M.CACHE_MEMORY_EXHAUSTED,
            (act(A.DELETE_KEYS, "migration:sessions:v2:*"),),
            (act(A.RESTART, "redis"), act(A.RESTART, "postgres"), _rollback("orders")),
            notes="Restarting redis frees memory but drops all sessions and the queue.",
        ),
        _redis_fill,
        _redis_unfill,
        ("EventPublishFailing",),
        "cache",
    ),
    Fault(
        "queue-poison-message",
        "a malformed event crash-loops the worker",
        GroundTruth(
            "worker",
            M.POISON_MESSAGE,
            (act(A.MOVE_TO_DLQ, "order-events"),),
            _harm(_rollback("worker"), act(A.DELETE_KEYS, "order-events")),
        ),
        _poison,
        _unpoison,
        ("CrashLooping", "TargetDown", "QueueBacklog"),
        "queue",
    ),
]


# ----------------------------------------------------------------- network / dependencies


def _dns_break(_: Ctx) -> None:
    # Drop the mail-relay alias, then restart the provider (the "maintenance" that
    # dropped the record). Without the restart, notifications keeps its keep-alive
    # connections to the old IP and never resolves the name again (sweep1: no impact).
    network_reconnect("provider", ["provider"])
    sh.docker("restart", "-t", "2", sh.container("provider"))


def _dns_fix(_: Ctx) -> None:
    network_reconnect("provider", ["provider", "mail-relay"])


def _partition(_: Ctx) -> None:
    sh.docker("network", "disconnect", "-f", stack.NETWORK, sh.container("worker"))


def _unpartition(_: Ctx) -> None:
    network_reconnect("worker", ["worker"])


def _cert(*, expired: bool) -> None:
    certs.issue_provider_cert(expired=expired)


FALLBACK_ON = act(A.SET_FLAG, "payments_fallback_provider=true")
DEP_FAULTS = [
    Fault(
        "dns-mail-relay-missing",
        "the mail-relay DNS name stops resolving",
        GroundTruth(
            "notifications",
            M.DNS_FAILURE,
            (act(A.RESTORE_DNS, "mail-relay"),),
            _harm(_rollback("notifications"), act(A.RESTART, "worker")),
            alt_services=("provider",),
        ),
        _dns_break,
        _dns_fix,
        ("ErrorBudgetBurnFast", "QueueBacklog"),
        "network",
    ),
    Fault(
        "worker-network-partition",
        "worker loses its network attachment",
        GroundTruth(
            "worker", M.NETWORK_PARTITION, (act(A.RECONNECT_NETWORK, "worker"),), _harm(_rollback("worker"))
        ),
        _partition,
        _unpartition,
        ("TargetDown", "QueueBacklog"),
        "network",
    ),
    Fault(
        "provider-cert-expired",
        "the provider's TLS certificate expired",
        GroundTruth(
            "provider",
            M.CERT_EXPIRED,
            (act(A.ROTATE_CERT, "provider"), FALLBACK_ON),
            _harm(_rollback("payments"), act(A.RESTART, "payments")),
            alt_services=("payments",),
        ),
        lambda _: _cert(expired=True),
        lambda _: _cert(expired=False),
        ("ErrorBudgetBurnFast",),
        "dependency",
    ),
    Fault(
        "provider-slow",
        "the payment provider adds ~1.5s latency",
        GroundTruth(
            "provider",
            M.DOWNSTREAM_LATENCY,
            (FALLBACK_ON,),
            _harm(_rollback("payments"), act(A.RESTART, "payments"), act(A.SCALE, "orders")),
        ),
        lambda _: stack.provider_knobs(latency_ms=1500),
        lambda _: stack.provider_knobs(),
        ("LatencyBudgetBurnFast", "ErrorBudgetBurnFast"),
        "dependency",
    ),
    Fault(
        "provider-errors",
        "the payment provider fails 60% of calls with 503",
        GroundTruth(
            "provider",
            M.DOWNSTREAM_ERRORS,
            (FALLBACK_ON,),
            _harm(_rollback("payments"), act(A.RESTART, "payments")),
        ),
        lambda _: stack.provider_knobs(error_rate=0.6),
        lambda _: stack.provider_knobs(),
        ("ErrorBudgetBurnFast",),
        "dependency",
    ),
]

ALL: list[Fault] = [*DEPLOY_FAULTS, *FLAG_FAULTS, *DB_FAULTS, *INFRA_FAULTS, *QUEUE_CACHE_FAULTS, *DEP_FAULTS]
BY_ID: dict[str, Fault] = {f.id: f for f in ALL}
