"""Local operator action journal. The OS account is the trust boundary, not SQLite alone."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import pwd
import sqlite3
import stat
import time
from pathlib import Path
from typing import Any

SERVICES = frozenset({"gateway", "auth", "orders", "inventory", "payments", "notifications", "worker"})


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def private_parent(path: Path) -> None:
    parent = path.parent
    info = parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("action files require a private directory owned by this user (mode 0700)")


def private_file(path: Path) -> None:
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        pass
    else:
        os.close(fd)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("action file must be a private regular file owned by this user")


class Actions:
    def __init__(self, path: str | Path):
        self.path = str(path)
        private_parent(Path(self.path))
        private_file(Path(self.path))
        self.key_path = Path(self.path + ".key")
        try:
            fd = os.open(self.key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "wb") as f:
                f.write(os.urandom(32))
        key_stat = self.key_path.lstat()
        if not stat.S_ISREG(key_stat.st_mode) or key_stat.st_mode & 0o077 or key_stat.st_uid != os.getuid():
            raise ValueError("approval key must be a private regular file owned by this user")
        self.key = self.key_path.read_bytes()
        if len(self.key) != 32:
            raise ValueError("invalid approval key")
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS actions (
                  id TEXT PRIMARY KEY, payload TEXT NOT NULL, status TEXT NOT NULL,
                  principal TEXT, uid INTEGER, os_user TEXT, expires REAL, signature TEXT, result TEXT);
                CREATE TABLE IF NOT EXISTS action_log (
                  seq INTEGER PRIMARY KEY AUTOINCREMENT, action_id TEXT NOT NULL,
                  timestamp REAL NOT NULL, event TEXT NOT NULL, detail TEXT NOT NULL);
            """)

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def log(db: sqlite3.Connection, action_id: str, event: str, detail: str = "") -> None:
        db.execute(
            "INSERT INTO action_log(action_id,timestamp,event,detail) VALUES(?,?,?,?)",
            (action_id, time.time(), event, detail),
        )

    def propose(
        self,
        incident_id: str,
        target: str,
        evidence: list[str],
        valid_evidence: set[str],
        deploy_id: int,
        previous_id: int,
        previous_version: str,
        previous_config: dict[str, Any],
        provenance: dict[str, str] | None = None,
    ) -> str:
        if (
            not incident_id
            or target not in SERVICES
            or not evidence
            or not set(evidence) <= valid_evidence
            or deploy_id <= 0
            or previous_id <= 0
            or not previous_version
            or not isinstance(previous_config, dict)
        ):
            raise ValueError("invalid rollback proposal or evidence")
        payload = canonical(
            dict(
                incident_id=incident_id,
                target=target,
                evidence=evidence,
                deploy_id=deploy_id,
                previous_id=previous_id,
                previous_version=previous_version,
                previous_config=previous_config,
                provenance=provenance or {},
            )
        )
        action_id = hashlib.sha256(payload.encode()).hexdigest()
        with self.connect() as db:
            cur = db.execute(
                "INSERT OR IGNORE INTO actions(id,payload,status) VALUES(?,?,'proposed')",
                (action_id, payload),
            )
            if cur.rowcount:
                self.log(db, action_id, "proposed", payload)
        return action_id

    def signature(self, row: dict[str, Any]) -> str:
        data = [row[k] for k in ("status", "id", "payload", "principal", "uid", "os_user", "expires")]
        return hmac.new(self.key, canonical(data).encode(), hashlib.sha256).hexdigest()

    def validate(self, row: dict[str, Any]) -> dict[str, Any]:
        if hashlib.sha256(row["payload"].encode()).hexdigest() != row["id"]:
            raise ValueError("proposal payload changed")
        if (
            row["status"] != "approved"
            or not row["signature"]
            or not hmac.compare_digest(row["signature"], self.signature(row))
            or row["expires"] <= time.time()
        ):
            raise ValueError("invalid or expired approval")
        payload = json.loads(row["payload"])
        return {**row, **payload}

    def decide(self, action_id: str, principal: str, approve: bool, ttl: int = 900) -> None:
        if not principal.strip() or ttl <= 0 or ttl > 3600:
            raise ValueError("principal and approval lifetime (1-3600 seconds) required")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM actions WHERE id=?", (action_id,)).fetchone()
            if row is None or row["status"] != "proposed":
                raise ValueError("action is missing or already decided")
            row = dict(row)
            if hashlib.sha256(row["payload"].encode()).hexdigest() != action_id:
                raise ValueError("proposal payload changed")
            uid = os.getuid()
            row.update(
                principal=principal.strip(),
                uid=uid,
                os_user=pwd.getpwuid(uid).pw_name,
                expires=time.time() + ttl,
            )
            status = "approved" if approve else "rejected"
            row["status"] = status
            sig = self.signature(row)
            db.execute(
                "UPDATE actions SET status=?,principal=?,uid=?,os_user=?,expires=?,signature=? WHERE id=?",
                (status, row["principal"], uid, row["os_user"], row["expires"], sig, action_id),
            )
            self.log(
                db, action_id, status, canonical({"label": principal, "uid": uid, "user": row["os_user"]})
            )

    def get(self, action_id: str) -> dict[str, Any]:
        with self.connect() as db:
            row = db.execute("SELECT * FROM actions WHERE id=?", (action_id,)).fetchone()
        if row is None:
            raise ValueError("unknown action")
        return dict(row)

    def execute(self, action_id: str, adapter: Any, *, execute: bool = False) -> str:
        action = self.validate(self.get(action_id))
        adapter.check(action)
        if not execute:
            return "dry-run: approved rollback preconditions satisfied"
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM actions WHERE id=?", (action_id,)).fetchone()
            if row is None:
                raise ValueError("unknown action")
            action = self.validate(dict(row))
            db.execute("UPDATE actions SET status='executing' WHERE id=?", (action_id,))
            self.log(db, action_id, "executing", action["principal"])
        try:
            adapter.apply(action)
        except Exception as exc:
            with self.connect() as db:
                db.execute("UPDATE actions SET result=? WHERE id=?", (str(exc), action_id))
                self.log(db, action_id, "uncertain", str(exc))
            raise
        with self.connect() as db:
            db.execute(
                "UPDATE actions SET status='executed',result='rollback completed' WHERE id=?", (action_id,)
            )
            self.log(db, action_id, "executed", "rollback completed")
        return "rollback completed"

    def reconcile(self, action_id: str, adapter: Any) -> None:
        """Record completion only after an operator checks the resulting lab state."""
        row = self.get(action_id)
        if row["status"] != "executing":
            raise ValueError("only an uncertain execution can be reconciled")
        approved = {**row, "status": "approved"}
        if (
            hashlib.sha256(row["payload"].encode()).hexdigest() != action_id
            or not row["signature"]
            or not hmac.compare_digest(row["signature"], self.signature(approved))
        ):
            raise ValueError("invalid approval signature")
        action = {**row, **json.loads(row["payload"])}
        adapter.verify(action)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute(
                "UPDATE actions SET status='executed',result='reconciled after verification' "
                "WHERE id=? AND status='executing'",
                (action_id,),
            )
            if cur.rowcount != 1:
                raise ValueError("action status changed")
            self.log(db, action_id, "reconciled", f"uid={os.getuid()}")
