"""Building blocks used by fault implementations."""

from __future__ import annotations

import contextlib
import threading
import time
from collections.abc import Callable
from typing import Any

import psycopg

from .. import deploys, sh, stack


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
    """Opens idle connections until Postgres refuses, leaving `spare` slots."""

    def __init__(self, app: str, spare: int = 2) -> None:
        self.app, self.conns = app, []
        with stack.pg() as c:
            row = c.execute(
                "SELECT current_setting('max_connections')::int - count(*) FROM pg_stat_activity"
            ).fetchone()
        assert row is not None
        target = max(0, int(row[0]) - spare)
        for _ in range(target):
            try:
                self.conns.append(psycopg.connect(deploys.PG_DSN, application_name=app, connect_timeout=5))
            except psycopg.OperationalError:
                break

    def stop(self) -> None:
        for c in self.conns:
            with contextlib.suppress(psycopg.Error):
                c.close()
        self.conns.clear()


def hold_until_stopped(
    sql: str, params: tuple[Any, ...] = ()
) -> Callable[[psycopg.Connection[Any], threading.Event], None]:
    """Run sql inside an open transaction and keep it open (holds its locks)."""

    def body(c: psycopg.Connection[Any], stop: threading.Event) -> None:
        c.execute(sql, params)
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
