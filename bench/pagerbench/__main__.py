"""CLI: python -m pagerbench <command> (see --help)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from . import certs, deploys, runner, sh, stack
from .faults.catalog import ALL, BY_ID


def _summarize(run_dir: Path) -> str:
    rows = [json.loads(line) for line in (run_dir / "results.jsonl").read_text().splitlines() if line.strip()]
    by: dict[str, list[dict[str, object]]] = defaultdict(list)
    for r in rows:
        by[str(r["fault_id"])].append(r)
    out = [
        "| fault | n | valid | detected | det. rate | latency s (min/median/max) | first alerts |",
        "|---|---|---|---|---|---|---|",
    ]
    tot_valid = tot_det = 0
    for fid in sorted(by):
        rs = by[fid]
        valid = [r for r in rs if r["status"] in ("detected", "undetected")]
        det = [r for r in valid if r["status"] == "detected"]
        lat = sorted(float(r["detection_latency_s"]) for r in det)  # type: ignore[arg-type]
        lat_s = f"{lat[0]:.0f}/{lat[len(lat) // 2]:.0f}/{lat[-1]:.0f}" if lat else "-"
        firsts = ", ".join(sorted({str(r["first_alert"]) for r in det}))
        rate = f"{len(det) / len(valid):.0%}" if valid else "-"
        out.append(f"| {fid} | {len(rs)} | {len(valid)} | {len(det)} | {rate} | {lat_s} | {firsts} |")
        tot_valid += len(valid)
        tot_det += len(det)
    invalid = sum(1 for r in rows if r["status"] == "invalid")
    errors = sum(1 for r in rows if r["status"] == "error")
    out.append(
        f"\nTotal: {len(rows)} incidents, {tot_valid} valid, {tot_det} detected, "
        f"{invalid} invalid (health gate), {errors} errors."
    )
    return "\n".join(out)


def _claude_agent(cfg: dict[str, Any]) -> runner.AgentFn:
    # Imported lazily: detection-only runs must not need the agent or credentials.
    from pageragent.__main__ import investigate
    from pageragent.graph import Budget
    from pageragent.llm import make_model

    def fn(alerts: list[dict[str, Any]], out: Path, incident_id: str) -> dict[str, Any]:
        providers = tuple(cfg["providers"].split(",")) if cfg.get("providers") else None
        model = make_model(cfg["backend"], cfg["model"], cfg["effort"], providers)
        st = investigate(
            alerts,
            out,
            incident_id,
            model,
            runbooks=cfg["runbooks"],
            budget=Budget(max_llm_calls=cfg["max_llm_calls"]),
        )
        rep = st["report"]
        return {
            "status": st["status"],
            "root_cause": rep["root_cause"] if rep else None,
            "remediation": rep["remediation"] if rep else None,
            "confidence": rep["confidence"] if rep else None,
            "usage": st["usage"],
            "ttd_s": round((st["finished_at"] or 0) - st["started_at"], 1),
        }

    return fn


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pagerbench")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("certs", help="create lab CA and a valid provider cert")
    sub.add_parser("reset", help="return the stack to baseline")
    sub.add_parser("list", help="list faults with ground truth")
    p = sub.add_parser("run", help="run incidents (inject, wait for page, collect, revert)")
    p.add_argument("--faults", default="all", help="comma-separated ids or 'all'")
    p.add_argument("--reps", type=int, default=1)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--hold", type=float, default=20, help="seconds to keep the fault live after the page")
    # Must exceed slow-burn detection time: a burn just over the 6x threshold
    # took ~160-240 s to page in tracing (db-heavy-query), plus alert routing.
    p.add_argument("--detect-timeout", type=float, default=360)
    p.add_argument("--out", type=Path, default=None)
    p.add_argument(
        "--agent",
        choices=["none", "llm", "claude"],
        default="none",
        help="investigate after the page (llm = any backend; claude is a legacy alias)",
    )
    p.add_argument("--backend", choices=["anthropic", "openrouter"], default="anthropic")
    p.add_argument("--model", default=None, help="default: claude-opus-5-5 / z-ai/glm-5.3-flash by backend")
    p.add_argument("--providers", default=None, help="openrouter provider order (default relace,morph)")
    p.add_argument("--effort", default="medium")
    p.add_argument("--max-llm-calls", type=int, default=30)
    p.add_argument("--no-runbooks", action="store_true")
    p = sub.add_parser("summarize")
    p.add_argument("run_dir", type=Path)
    p = sub.add_parser("deploy")
    p.add_argument("service")
    p.add_argument("--version")
    p.add_argument("--set", action="append", default=[], metavar="KEY=VAL")
    p.add_argument("--message", default="manual deploy")
    p = sub.add_parser("rollback")
    p.add_argument("service")
    p = sub.add_parser("flag")
    p.add_argument("name")
    p.add_argument("state", choices=["on", "off"])
    a = ap.parse_args(argv)

    if a.cmd == "certs":
        certs.init_ca()
        print("provider cert valid until", certs.issue_provider_cert())
    elif a.cmd == "reset":
        stack.reset()
    elif a.cmd == "list":
        for f in ALL:
            t = f.truth
            fixes = ", ".join(map(str, t.acceptable_actions))
            print(f"{f.id:30} {t.service:14} {t.mechanism.value:22} fix={fixes}")
        print(f"\n{len(ALL)} faults, {len({f.truth.mechanism for f in ALL})} distinct mechanisms")
    elif a.cmd == "run":
        ids = [f.id for f in ALL] if a.faults == "all" else a.faults.split(",")
        unknown = [i for i in ids if i not in BY_ID]
        if unknown:
            print("unknown faults:", unknown, file=sys.stderr)
            return 2
        out = a.out or sh.ROOT / "runs" / time.strftime("detect-%Y%m%d-%H%M%S")
        agent, agent_cfg = None, None
        if a.agent in ("llm", "claude"):
            agent_cfg = {
                "kind": "tool_agent",
                "backend": a.backend,
                "model": a.model,
                "providers": a.providers,
                "effort": a.effort,
                "max_llm_calls": a.max_llm_calls,
                "runbooks": not a.no_runbooks,
            }
            agent = _claude_agent(agent_cfg)
        runner.run(
            ids,
            reps=a.reps,
            seed=a.seed,
            out_dir=out,
            hold_s=a.hold,
            detect_timeout_s=a.detect_timeout,
            agent=agent,
            agent_config=agent_cfg,
        )
        print(_summarize(out))
        print(f"\nartifacts: {out}")
    elif a.cmd == "summarize":
        print(_summarize(a.run_dir))
    elif a.cmd == "deploy":
        env = dict(kv.split("=", 1) for kv in a.set)
        deploys.deploy(a.service, version=a.version, set_env=env, actor="manual", message=a.message)
    elif a.cmd == "rollback":
        deploys.rollback(a.service)
    elif a.cmd == "flag":
        deploys.set_flag(a.name, a.state == "on", actor="manual")
    return 0


if __name__ == "__main__":
    sys.exit(main())
