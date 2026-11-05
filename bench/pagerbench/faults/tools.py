"""Building blocks used by fault implementations."""

from __future__ import annotations

import contextlib
import threading
import time
from collections.abc import Callable
from typing import Any

import psycopg
import redis

from .. import deploys, sh, stack

redis_errors = (redis.ResponseError, redis.ConnectionError, redis.TimeoutError)


class DBSessions:
    """Background Postgres sessions with a given application_name.

    `body` runs in each thread with its own connection until stop() is called.
    The application_name is what an investigator sees in pg_stat_activity.
    """

    def __init__(
        self, app: str, n: int, body: Callable[[psycopg.Connection[Any], threading.Event], None]
    ) -> None:
        self.app, self.stop_ev, self.threads = app, threading.Event(), []
        self.errors: list[str] = []
        for _ in range(n):
            t = threading.Thread(target=self._run, args=(body,), daemon=True)
            t.start()
            self.threads.append(t)
        # Fail the injection loudly if the sessions did not take hold. sweep1's
        # lock-contention fault errored on its first statement and was silently
        # scored as "undetected".
        time.sleep(1.5)
        if self.errors or not any(t.is_alive() for t in self.threads):
            self.stop()
            raise RuntimeError(f"{app} sessions failed to start: {self.errors or 'all exited'}")

    def _run(self, body: Callable[[psycopg.Connection[Any], threading.Event], None]) -> None:
        try:
            with psycopg.connect(deploys.PG_DSN, application_name=self.app, connect_timeout=5) as c:
                body(c, self.stop_ev)
        except psycopg.Error as e:
            if not self.stop_ev.is_set():
                self.errors.append(str(e).strip())

    def stop(self) -> None:
        self.stop_ev.set()
        with stack.pg() as c:  # also unblocks sessions stuck in long statements
            c.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name = %s",
                (self.app,),
            )
        for t in self.threads:
            t.join(10)


class ConnHog:
    """A leaky client: keeps opening idle connections and never closes them.

    It takes every free slot at once, then keeps retrying, so slots that app pools
    free when they recycle connections (MaxConnLifetime) are taken too, and the
    apps' reconnects fail with "too many clients". Grabbing the free slots once is
    not enough. The pools already hold the connections they need at baseline load
    (sweep1: no user impact).
    """

    def __init__(self, app: str, retry_s: float = 0.02) -> None:
        self.app, self.conns, self.stop_ev = app, list[psycopg.Connection[Any]](), threading.Event()
        self._grab()
        if not self.conns:
            raise RuntimeError(f"{app}: could not open any connection")
        self.thread = threading.Thread(target=self._loop, args=(retry_s,), daemon=True)
        self.thread.start()

    def _grab(self) -> None:
        while not self.stop_ev.is_set():
            try:
                c = psycopg.connect(deploys.PG_DSN, application_name=self.app, connect_timeout=2)
            except psycopg.OperationalError:
                return
            self.conns.append(c)

    def _loop(self, retry_s: float) -> None:
        while not self.stop_ev.wait(retry_s):
            self._grab()

    def stop(self) -> None:
        self.stop_ev.set()
        self.thread.join(10)
        for c in self.conns:
            with contextlib.suppress(psycopg.Error):
                c.close()
        self.conns.clear()


class RedisFiller:
    """A runaway migration job: writes keys until maxmemory, then keeps writing.

    Writing once until the first OOM is not enough. Cache TTL expiries free a
    little memory, the app's writes then succeed again, and nothing pages
    (sweep1). This keeps taking whatever space is freed.
    """

    def __init__(self, prefix: str, blob_kb: int = 64, retry_s: float = 0.02) -> None:
        self.prefix, self.n, self.stop_ev = prefix, 0, threading.Event()
        self.blob = "x" * (blob_kb << 10)
        self.r = stack.redis_client()
        self._fill()
        self.thread = threading.Thread(target=self._loop, args=(retry_s,), daemon=True)
        self.thread.start()

    def _fill(self) -> None:
        while not self.stop_ev.is_set():
            try:
                self.r.set(f"{self.prefix}{self.n:06d}", self.blob)
            except redis_errors:
                return
            self.n += 1

    def _loop(self, retry_s: float) -> None:
        while not self.stop_ev.wait(retry_s):
            self._fill()

    def stop(self) -> None:
        self.stop_ev.set()
        self.thread.join(10)


def hold_until_stopped(
    sql: str, params: tuple[Any, ...] = ()
) -> Callable[[psycopg.Connection[Any], threading.Event], None]:
    """Run sql inside an open transaction and keep it open (holds its locks)."""

    def body(c: psycopg.Connection[Any], stop: threading.Event) -> None:
        c.execute(sql, params or None)  # () would still turn '%' into a placeholder
        stop.wait()
        c.rollback()

    return body


def loop_query(sql: str, pause_s: float = 0.0) -> Callable[[psycopg.Connection[Any], threading.Event], None]:
    def body(c: psycopg.Connection[Any], stop: threading.Event) -> None:
        c.autocommit = True
        while not stop.is_set():
            c.execute(sql)
            c.execute("SELECT 1")  # keep the session visibly busy between runs
            if pause_s:
                time.sleep(pause_s)

    return body


def docker_update_cpus(service: str, cpus: float) -> None:
    sh.docker("update", "--cpus", str(cpus), sh.container(service))


def network_reconnect(service: str, aliases: list[str]) -> None:
    sh.docker("network", "disconnect", "-f", stack.NETWORK, sh.container(service), check=False)
    args = ["network", "connect"]
    for a in aliases:
        args += ["--alias", a]
    sh.docker(*args, stack.NETWORK, sh.container(service))
