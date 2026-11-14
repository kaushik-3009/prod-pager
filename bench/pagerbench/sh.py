"""Thin subprocess and HTTP helpers (stdlib only, typed)."""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = Path(os.environ.get("PAGER_COMPOSE_FILE", str(ROOT / "deploy" / "compose.yaml")))
RUNTIME = ROOT / "runtime"
OVERRIDE_FILE = RUNTIME / "compose.override.yaml"
PROJECT = "pager"


class CommandError(RuntimeError):
    pass


def run(cmd: Sequence[str], *, check: bool = True, timeout: float = 120, input: str | None = None) -> str:
    """Run a command and return stdout. Raises CommandError with stderr on failure."""
    p = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout, input=input)
    if check and p.returncode != 0:
        raise CommandError(f"{' '.join(cmd)} -> {p.returncode}: {p.stderr.strip() or p.stdout.strip()}")
    return p.stdout


def compose(*args: str, timeout: float = 180) -> str:
    files = ["-f", str(COMPOSE_FILE)]
    if OVERRIDE_FILE.exists():
        files += ["-f", str(OVERRIDE_FILE)]
    return run(["docker", "compose", "-p", PROJECT, *files, *args], timeout=timeout)


def container(service: str) -> str:
    return f"{PROJECT}-{service}-1"


def docker(*args: str, check: bool = True, timeout: float = 60) -> str:
    return run(["docker", *args], check=check, timeout=timeout)


def http_json(method: str, url: str, body: Any = None, timeout: float = 10) -> tuple[int, Any]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw) if raw else None
        except json.JSONDecodeError:
            return e.code, raw.decode(errors="replace")


def poll[T](desc: str, fn: Callable[[], T | None], timeout: float, interval: float = 2.0) -> T:
    """Call fn until it returns a truthy value or the timeout expires."""
    deadline = time.monotonic() + timeout
    last: object = None
    while True:
        try:
            v = fn()
            if v:
                return v
            last = v
        except (OSError, CommandError) as e:
            last = e
        if time.monotonic() >= deadline:
            raise TimeoutError(f"timed out after {timeout:.0f}s waiting for {desc} (last={last!r})")
        time.sleep(interval)


def qs(**params: str) -> str:
    return urllib.parse.urlencode(params)
