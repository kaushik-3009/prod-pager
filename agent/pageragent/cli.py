"""`pager`: run the investigation agent against your own system.

    pager demo                                      # one investigation of a fictional shop, no setup
    pager check --config pager.toml                 # a real query per source, and no write access
    pager investigate --config pager.toml --alert alert.json
    pager serve --config pager.toml                 # alert webhooks: Alertmanager, Grafana, Uptime Kuma, ...

Without --config, check, investigate and serve use the benchmark lab (`make up`).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import alerts as alert_parse
from .config import Config, ConfigError, lab_config, load
from .llm import ScriptedModel


def _config(path: str | None) -> Config:
    return load(path) if path else lab_config()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="pager", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    from importlib.metadata import PackageNotFoundError, version

    try:
        ver = version("pager")
    except PackageNotFoundError:  # running from a source tree that is not installed
        ver = "unknown"
    ap.add_argument("--version", action="version", version=f"pager {ver}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    demo = sub.add_parser("demo", help="investigate a fictional shop's incident, with nothing to set up")
    demo.add_argument("--replay", action="store_true", help="replay the recorded run even if a key is set")
    demo.add_argument("--config", help="use this pager.toml's [model] for a live run (sources are ignored)")
    demo.add_argument("--out", default="pager-demo", help="where to write the files (default: ./pager-demo)")
    for name, help_text in (
        ("check", "check that every configured source is reachable (no model call)"),
        ("investigate", "investigate one alert payload and write a report"),
        ("serve", "receive alert webhooks and investigate them"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--config", help="pager.toml (default: the benchmark lab)")
    inv = sub.choices["investigate"]
    inv.add_argument("--alert", required=True, help="Alertmanager/Grafana webhook JSON, or a list of alerts")
    inv.add_argument("--out", default=None, help="reports directory (default: server.reports_dir)")
    inv.add_argument("--replay", help=argparse.SUPPRESS)  # transcript.jsonl: a scripted model for demos/tests
    a = ap.parse_args(argv)

    if a.cmd == "demo":
        from . import demo as demo_mod

        model_section = None
        if a.config:
            import tomllib

            try:
                model_section = tomllib.loads(Path(a.config).read_text()).get("model")
            except (OSError, tomllib.TOMLDecodeError) as e:
                print(f"config error: {e}", file=sys.stderr)
                return 2
            if not model_section:
                print(f"config error: {a.config} has no [model] section", file=sys.stderr)
                return 2
        try:
            return demo_mod.run(Path(a.out), model_section, replay=a.replay)
        except ConfigError as e:
            print(f"config error: {e}", file=sys.stderr)
            return 2

    from . import service

    try:
        cfg = _config(a.config)
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2

    if a.cmd == "check":
        results = service.check(cfg)
        for name, ok, detail in results:
            print(f"{'ok  ' if ok else 'FAIL'} {name:<11} {detail}")
        return 0 if all(ok for _, ok, _ in results) else 1

    model = (
        ScriptedModel.from_transcript(a.replay)
        if getattr(a, "replay", None)
        else service.model_from_config(cfg)
    )
    if a.cmd == "serve":
        service.serve(cfg, model)
        return 0

    try:
        firing = alert_parse.from_webhook(json.loads(Path(a.alert).read_text()))
    except (OSError, ValueError, alert_parse.AlertError) as e:
        print(f"alert error: {e}", file=sys.stderr)
        return 2
    if not firing:
        print("no firing alerts in the payload", file=sys.stderr)
        return 2
    reports = Path(a.out or cfg.server.reports_dir)
    result = service.run_one(cfg, firing, service.incident_id_for(firing), model, reports)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "complete" else 1


if __name__ == "__main__":
    sys.exit(main())
