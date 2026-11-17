"""Loopback-only operator interface; the token is a cooperative local-user boundary."""

from __future__ import annotations

import hmac
import json
import os
import secrets
import stat
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

from .actions import Actions, private_parent
from .page import HTML
from .proposal import excerpt, redact_config


def token_file(path: Path) -> str:
    private_parent(path)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(32))
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077 or st.st_uid != os.getuid():
        raise ValueError("web token must be a private regular file owned by this user")
    token = path.read_text()
    if len(token) < 32:
        raise ValueError("invalid web token")
    return token


def redact_review(value: Any) -> Any:
    if isinstance(value, str):
        return excerpt(value, 1500)
    if isinstance(value, list):
        return [redact_review(item) for item in value]
    if isinstance(value, dict):
        return {key: redact_review(item) for key, item in redact_config(value).items()}
    return value


def review_row(row: dict[str, Any]) -> dict[str, Any]:
    """Avoid exposing signed execution configuration secrets in review responses."""
    row.pop("signature", None)
    for key, value in row.items():
        if key != "payload" and isinstance(value, str):
            row[key] = excerpt(value, 1500)
    payload = json.loads(row["payload"])
    payload["previous_config"] = redact_config(payload.get("previous_config", {}))
    provenance = payload.get("provenance", {})
    if isinstance(provenance, dict) and isinstance(provenance.get("review_json"), str):
        try:
            provenance["review_json"] = json.dumps(redact_review(json.loads(provenance["review_json"])))
        except (ValueError, TypeError):
            provenance["review_json"] = "[unavailable: malformed review]"
    row["payload"] = json.dumps(payload)
    return row


def make_server(
    store: Actions, adapter: Any, token: str, port: int = 8766, execute: bool = False
) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass  # URLs and credentials are never logged.

        def respond(self, code: int, payload: Any, content_type: str = "application/json") -> None:
            body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; "
                "style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(body)

        def guard(self, post: bool = False) -> bool:
            host = f"127.0.0.1:{cast(ThreadingHTTPServer, self.server).server_port}"
            if self.headers.get("Host") != host:
                self.respond(403, {"error": "invalid host"})
                return False
            if post and self.headers.get("Origin") != f"http://{host}":
                self.respond(403, {"error": "invalid origin"})
                return False
            supplied = self.headers.get("Authorization", "")
            if not hmac.compare_digest(supplied, "Bearer " + token):
                self.respond(403, {"error": "authorization required"})
                return False
            return True

        def do_GET(self) -> None:
            if (
                self.path == "/"
                and self.headers.get("Host")
                == f"127.0.0.1:{cast(ThreadingHTTPServer, self.server).server_port}"
            ):
                self.respond(200, HTML.encode(), "text/html; charset=utf-8")
                return
            if not self.guard():
                return
            if self.path == "/api/actions":
                with store.connect() as db:
                    rows = [
                        dict(row)
                        for row in db.execute(
                            "SELECT id,payload,status,principal,uid,os_user,"
                            "expires,result FROM actions ORDER BY rowid DESC"
                        )
                    ]
                self.respond(
                    200, {"actions": [review_row(row) for row in rows], "execution_enabled": execute}
                )
            elif self.path.startswith("/api/actions/"):
                try:
                    row = store.get(self.path.removeprefix("/api/actions/"))
                    self.respond(200, review_row(row))
                except ValueError:
                    self.respond(404, {"error": "action not found"})
            else:
                self.respond(404, {"error": "not found"})

        def do_POST(self) -> None:
            if not self.guard(post=True):
                return
            parts = self.path.split("/")
            if (
                len(parts) != 5
                or parts[1:3] != ["api", "actions"]
                or parts[4] not in ("approve", "reject", "execute")
            ):
                self.respond(404, {"error": "not found"})
                return
            if self.headers.get("Content-Type") != "application/json":
                self.respond(415, {"error": "JSON required"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 2 or length > 4096:
                    raise ValueError("invalid request length")
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict) or set(data) - {"principal"}:
                    raise ValueError("invalid request")
                if parts[4] == "execute":
                    result = store.execute(parts[3], adapter, execute=execute)
                else:
                    principal = data.get("principal", "")
                    if not isinstance(principal, str) or len(principal) > 200:
                        raise ValueError("invalid operator label")
                    store.decide(parts[3], principal, parts[4] == "approve")
                    result = "decision recorded"
                self.respond(200, {"result": result})
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self.respond(400, {"error": str(exc)})
            except Exception:  # noqa: BLE001 -- do not disclose internal errors over HTTP
                self.respond(500, {"error": "operation failed; inspect the action journal"})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
