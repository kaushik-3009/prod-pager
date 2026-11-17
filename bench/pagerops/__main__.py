"""Local operator CLI: python -m pagerops --help."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import psycopg

from pagerbench import deploys, sh

from .actions import Actions


class LabRollback:
    def check(self, action: dict[str, Any]) -> None:
        # Refuse remote Docker contexts and arbitrary Compose files/overrides.
        if os.environ.get("DOCKER_HOST") or os.environ.get("DOCKER_CONTEXT"):
            raise ValueError("remote or overridden Docker context is not allowed")
        endpoint = subprocess.run(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if endpoint not in (
            "unix:///var/run/docker.sock",
            "unix://" + str(Path.home() / ".docker/run/docker.sock"),
        ):
            raise ValueError("Docker context must use a local Unix socket")
        base = sh.ROOT / "deploy" / "compose.yaml"
        cloud = sh.RUNTIME / "cloud-base.json"
        selected = sh.COMPOSE_FILE.resolve()
        if selected not in (base, cloud) or sh.PROJECT != "pager":
            raise ValueError("only the local pager lab is allowed")
        if selected == cloud:
            expected = json.loads(
                subprocess.run(
                    ["docker", "compose", "--profile", "ui", "-f", str(base), "config", "--format", "json"],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
            )
            actual = json.loads(cloud.read_text())
            local = "localhost,127.0.0.1,::1," + ",".join(expected["services"]) + ",mail-relay"
            for service in actual.get("services", {}).values():
                env = service.get("environment", {})
                if env.pop("NO_PROXY", None) != local or env.pop("no_proxy", None) != local:
                    raise ValueError("cloud proxy exclusions differ from the trusted model")
                if not env:
                    service.pop("environment", None)
            if actual != expected:
                raise ValueError("cloud Compose model differs from trusted base")
        if sh.OVERRIDE_FILE.exists() and sh.OVERRIDE_FILE.read_text() != deploys.render_override(
            deploys.load_state()
        ):
            raise ValueError("deployment override differs from local state")
        raw = subprocess.run(
            ["docker", "inspect", f"pager-{action['target']}-1"], capture_output=True, text=True, check=True
        ).stdout
        labels = json.loads(raw)[0]["Config"]["Labels"]
        if (
            labels.get("com.docker.compose.project") != "pager"
            or labels.get("com.docker.compose.service") != action["target"]
        ):
            raise ValueError("target container is not in the pager project")
        files = labels.get("com.docker.compose.project.config_files", "").split(",")
        if (
            not files
            or Path(files[0]).resolve() != selected
            or any(Path(f).resolve() != sh.OVERRIDE_FILE.resolve() for f in files[1:])
        ):
            raise ValueError("target container uses unexpected Compose files")
        with psycopg.connect(deploys.PG_DSN, connect_timeout=5) as conn:
            rows = conn.execute(
                "SELECT id, version, config FROM ops.deploys WHERE service=%s "
                "ORDER BY ts DESC,id DESC LIMIT 2",
                (action["target"],),
            ).fetchall()
        if (
            len(rows) != 2
            or rows[0][0] != action["deploy_id"]
            or rows[1][0] != action["previous_id"]
            or rows[1][1] != action["previous_version"]
            or dict(rows[1][2] or {}) != action["previous_config"]
        ):
            raise ValueError("deploy precondition changed")
        state = deploys.load_state()[action["target"]]
        if state.version != rows[0][1] or state.env != dict(rows[0][2] or {}):
            raise ValueError("local deployment state does not match ledger")

    def apply(self, action: dict[str, Any]) -> None:
        with deploys.control_lock():
            self.check(action)
            state = deploys.load_state()
            current_version = state[action["target"]].version
            state[action["target"]].version = action["previous_version"]
            state[action["target"]].env = action["previous_config"]
            deploys.save_state(state)
            deploys.apply([action["target"]])
            deploys._ledger(
                action["target"],
                action["previous_version"],
                current_version,
                action["previous_config"],
                action["principal"],
                f"Approved action {action['id']}",
            )

    def verify(self, action: dict[str, Any]) -> None:
        # Require both the exact approved desired state and this action's ledger marker.
        with psycopg.connect(deploys.PG_DSN, connect_timeout=5) as conn:
            row = conn.execute(
                "SELECT version, config, message FROM ops.deploys WHERE service=%s "
                "ORDER BY ts DESC,id DESC LIMIT 1",
                (action["target"],),
            ).fetchone()
        state = deploys.load_state()[action["target"]]
        if (
            not row
            or row[0] != action["previous_version"]
            or dict(row[1] or {}) != action["previous_config"]
            or row[2] != f"Approved action {action['id']}"
            or state.version != row[0]
            or state.env != dict(row[1] or {})
        ):
            raise ValueError("rollback state and ledger do not establish completion")


def main() -> None:
    parser = argparse.ArgumentParser(prog="pagerops", description=__doc__)
    default_db = "runtime/operator/actions.db"
    parser.add_argument("--db", default=default_db)
    sub = parser.add_subparsers(dest="command", required=True)
    helps = {
        "show": "print one proposed action as JSON",
        "approve": "approve a proposed action",
        "reject": "reject a proposed action",
        "execute": "dry-run an approved action, or perform it with --execute",
        "reconcile": "record an interrupted execution as done after verifying the lab state",
    }
    for name, text in helps.items():
        p = sub.add_parser(name, help=text)
        p.add_argument("id")
        if name in ("approve", "reject"):
            p.add_argument("--principal", required=True)
            p.add_argument("--ttl", type=int, default=900)
        if name == "execute":
            p.add_argument("--execute", action="store_true", help="perform the approved local lab rollback")
    proposal = sub.add_parser("propose", help="propose a rollback from an investigator report")
    proposal.add_argument("--report", required=True, type=Path)
    proposal.add_argument("--transcript", required=True, type=Path)
    proposal.add_argument("--run", required=True, type=Path)
    proposal.add_argument("--allow-budget-exhausted", action="store_true")
    web = sub.add_parser("serve", help="serve the local approval page")
    web.add_argument("--port", type=int, default=8766)
    web.add_argument("--execute", action="store_true", help="enable approved lab writes")
    args = parser.parse_args()
    if args.db == default_db:
        Path(args.db).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    actions = Actions(args.db)
    if args.command == "propose":
        from .proposal import propose_from_report

        if args.allow_budget_exhausted:
            print(
                "Warning: a budget-exhausted report may contain unresolved uncertainty.",
                file=sys.stderr,
            )
        print(
            propose_from_report(
                actions, LabRollback(), args.report, args.transcript, args.run, args.allow_budget_exhausted
            )
        )
    elif args.command == "serve":
        from .web import make_server, token_file

        token_path = Path(args.db + ".web-token").resolve()
        token = token_file(token_path)
        server = make_server(actions, LabRollback(), token, args.port, args.execute)
        print(
            f"Local operator page: http://127.0.0.1:{server.server_port}/; token file: {token_path}",
            flush=True,
        )
        server.serve_forever()
    elif args.command == "show":
        print(json.dumps(actions.get(args.id), indent=2))
    elif args.command in ("approve", "reject"):
        actions.decide(args.id, args.principal, args.command == "approve", args.ttl)
    elif args.command == "reconcile":
        actions.reconcile(args.id, LabRollback())
    else:
        print(actions.execute(args.id, LabRollback(), execute=args.execute))


if __name__ == "__main__":
    main()
