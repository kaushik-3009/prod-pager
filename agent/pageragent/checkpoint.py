"""Durable run state: LangGraph checkpoints plus a journal that makes resumes safe.

The journal records, per incident, the run's identity and the context of its
first request, and each model request by ordinal with its response. A resumed
run replays completed requests from it and refuses to resend one whose outcome
is unknown, so nothing is billed twice.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any


class RequestInterrupted(RuntimeError):
    """A journaled request may have been billed, or differs from the one saved for its slot."""


class BudgetExceeded(RequestInterrupted):
    """A request was refused before it was sent."""


class IdentityMismatch(ValueError):
    """A checkpoint belongs to a different run configuration."""


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class Checkpoint:
    """Durable state of a run: LangGraph checkpoints in `path`, and in `path.requests.sqlite`
    the run's identity and saved context plus a journal of model requests by ordinal."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.db = sqlite3.connect(f"{path}.requests.sqlite")
        with self.db:
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS requests (incident TEXT, ordinal INTEGER, "
                "hash TEXT, response TEXT, PRIMARY KEY (incident, ordinal))"
            )
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS runs (incident TEXT PRIMARY KEY, identity TEXT, context TEXT)"
            )

    def __enter__(self) -> Checkpoint:
        return self

    def __exit__(self, *exc: object) -> None:
        self.db.close()

    def load_run(self, incident: str, identity: str) -> dict[str, Any] | None:
        """The saved context of this run, or None if the checkpoint has not seen it."""
        row = self.db.execute("SELECT identity, context FROM runs WHERE incident=?", (incident,)).fetchone()
        if row is None:
            return None
        if row[0] != identity:
            raise IdentityMismatch("checkpoint run identity differs from this investigation")
        context: dict[str, Any] = json.loads(row[1])
        return context

    def save_run(self, incident: str, identity: str, context: dict[str, Any]) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO runs VALUES (?, ?, ?)", (incident, identity, json.dumps(context))
            )

    def reserve(self, incident: str, ordinal: int, request_hash: str) -> dict[str, Any] | None:
        """Claim a request slot. Returns the saved response if that request already completed."""
        with self.db:
            inserted = self.db.execute(
                "INSERT OR IGNORE INTO requests VALUES (?, ?, ?, NULL)", (incident, ordinal, request_hash)
            ).rowcount
            saved_hash, response = self.db.execute(
                "SELECT hash, response FROM requests WHERE incident=? AND ordinal=?", (incident, ordinal)
            ).fetchone()
        if saved_hash != request_hash:
            raise RequestInterrupted("request changed for reserved ordinal")
        if response is None and not inserted:
            raise RequestInterrupted("request outcome unknown; refusing automatic retry")
        return json.loads(response) if response is not None else None

    def complete(self, incident: str, ordinal: int, response: dict[str, Any]) -> None:
        with self.db:
            self.db.execute(
                "UPDATE requests SET response=? WHERE incident=? AND ordinal=?",
                (json.dumps(response), incident, ordinal),
            )

    @contextmanager
    def saver(self) -> Iterator[Any]:
        from langgraph.checkpoint.sqlite import SqliteSaver

        conn = sqlite3.connect(str(self.path), check_same_thread=False)
        try:
            yield SqliteSaver(conn)
        finally:
            conn.close()
