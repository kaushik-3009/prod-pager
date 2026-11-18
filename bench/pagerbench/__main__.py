"""pagerbench: inject faults into the lab, page, let agent conditions investigate, score offline."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from . import agents, certs, runner, sh, stack
from .faults.catalog import ALL, BY_ID

DEFAULT_HOLD_S = 20  # keep the fault live after the page so post-page evidence exists
# Must exceed slow-burn detection: a burn just over the 6x threshold took ~160-240 s
# to page (db-heavy-query), plus alert routing.
DEFAULT_DETECT_TIMEOUT_S = 360


def _csv(value: str) -> list[str]:
    return [v for v in value.split(",") if v]


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="pagerbench", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="list faults with ground truth")
    p = sub.add_parser("run", help="inject -> detect -> investigate (optional) -> revert, then score")
    p.add_argument("--faults", default="all", help="comma-separated fault ids, or 'all'")
    p.add_argument("--reps", type=int, default=1)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument(
        "--hold", type=float, default=DEFAULT_HOLD_S, help="seconds the fault stays live after the page"
    )
    p.add_argument("--detect-timeout", type=float, default=DEFAULT_DETECT_TIMEOUT_S)
    p.add_argument("--out", type=Path, help="run directory (default runs/<timestamp>)")
    g = p.add_argument_group("agent conditions (every condition investigates the same live fault)")
    g.add_argument("--agent", choices=["none", "llm"], default="none")
    g.add_argument("--backend", choices=agents.BACKENDS, default="anthropic")
    g.add_argument("--model", type=_csv, default=[None], help="comma-separated; default per backend")
    g.add_argument("--providers", help="OpenRouter provider order, comma-separated")
    g.add_argument(
        "--provider-fallbacks",
        action="store_true",
        help="let OpenRouter fall through the --providers list in order (never outside it)",
    )
    g.add_argument(
        "--finalize-after",
        type=float,
        help="seconds into an investigation after which the agent must report (tool_agent only)",
    )
    g.add_argument("--strategies", type=_csv, default=["tool_agent"], help="tool_agent,single_prompt")
    g.add_argument("--no-runbooks", action="store_true", help="add a tool_agent condition without runbooks")
    g.add_argument("--max-llm-calls", type=int, default=30, help="per investigation")
    g.add_argument("--deadline", type=float, default=120, help="seconds per investigation")
    g.add_argument("--max-tokens", type=int, default=4096, help="max output tokens per model request")
    g.add_argument(
        "--max-cost-usd",
        type=float,
        help="run spend cap in USD; needs a backend that reports cost per response (openrouter). "
        "A condition runs only if spend so far plus its worst case "
        "(max-llm-calls x max-request-cost-usd) fits under the cap",
    )
    g.add_argument(
        "--max-request-cost-usd",
        type=float,
        default=0.015,
        help="assumed upper bound on one request's charge, used with --max-cost-usd (default 0.015)",
    )
    p = sub.add_parser("score", help="score run directories; write scorecard.json/.md, print the table")
    p.add_argument("run_dirs", nargs="+", type=Path)
    p.add_argument(
        "--out", type=Path, help="scorecard JSON path (default RUN_DIR/scorecard.json for one run)"
    )
    p.add_argument(
        "--truth",
        choices=["recorded", "catalog"],
        default="recorded",
        help="ground truth from each incident's recorded file (default), or the current catalogue",
    )
    p = sub.add_parser("compare", help="paired comparison of two conditions (scorecards or run dirs)")
    p.add_argument("a", type=Path)
    p.add_argument("b", type=Path)
    p.add_argument("--a-condition", help="needed when A has several conditions")
    p.add_argument("--b-condition", help="needed when B has several conditions")
    sub.add_parser("reset", help="return the lab to baseline")
    sub.add_parser("certs", help="create the lab CA and a valid provider cert")
    return ap


def _list() -> None:
    for f in ALL:
        t = f.truth
        fixes = ", ".join(map(str, t.acceptable_actions))
        print(f"{f.id:30} {t.service:14} {t.mechanism.value:22} fix={fixes}")
    print(f"\n{len(ALL)} faults, {len({f.truth.mechanism for f in ALL})} distinct mechanisms")


def _score(run_dirs: list[Path], out: Path | None, truth: str = "recorded") -> None:
    from .scoring import markdown, score_runs

    card = score_runs(run_dirs, truth)
    table = markdown(card)
    out = out or (run_dirs[0] / "scorecard.json" if len(run_dirs) == 1 else None)
    if out:
        out.write_text(json.dumps(card, indent=2) + "\n")
        out.with_suffix(".md").write_text(table)
    print(table, end="")


def _card(path: Path) -> dict[str, Any]:
    from .scoring import score_runs

    return score_runs([path]) if path.is_dir() else dict(json.loads(path.read_text()))


def _compare(a: argparse.Namespace, ap: argparse.ArgumentParser) -> None:
    from .compare import compare, conditions

    cards = _card(a.a), _card(a.b)
    chosen = []
    for card, name, flag in zip(
        cards, (a.a_condition, a.b_condition), ("--a-condition", "--b-condition"), strict=True
    ):
        found = conditions(card)
        if name is None and len(found) != 1:
            ap.error(f"{flag} required; conditions present: {found}")
        chosen.append(name or found[0])
    print(json.dumps(compare(*cards, *chosen), indent=2))


def _run(a: argparse.Namespace, ap: argparse.ArgumentParser) -> int:
    ids = [f.id for f in ALL] if a.faults == "all" else _csv(a.faults)
    if unknown := [i for i in ids if i not in BY_ID]:
        ap.error(f"unknown faults: {unknown}")
    conds: list[runner.Condition] = []
    if a.agent == "llm":
        if a.max_cost_usd is not None and a.backend == "anthropic":
            ap.error("--max-cost-usd needs per-response cost, which the anthropic backend does not report")
        try:
            configs = agents.conditions(
                backend=a.backend,
                models=a.model,
                strategies=a.strategies,
                no_runbooks=a.no_runbooks,
                providers=a.providers,
                provider_fallbacks=a.provider_fallbacks,
                finalize_after_s=a.finalize_after,
                max_llm_calls=a.max_llm_calls,
                deadline_s=a.deadline,
                max_tokens=a.max_tokens,
                max_request_cost_usd=a.max_request_cost_usd if a.max_cost_usd is not None else None,
            )
        except ValueError as e:
            ap.error(str(e))
        conds = [runner.Condition(c, agents.make_agent_fn(c)) for c in configs]
    out = a.out or sh.ROOT / "runs" / time.strftime("%Y%m%d-%H%M%S")
    runner.run(
        ids,
        reps=a.reps,
        seed=a.seed,
        out_dir=out,
        hold_s=a.hold,
        detect_timeout_s=a.detect_timeout,
        conditions=conds,
        max_cost_usd=a.max_cost_usd,
        log=lambda m: print(m, flush=True),
    )
    _score([out], None)
    print(f"\nartifacts: {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = _parser()
    a = ap.parse_args(argv)
    if a.cmd == "list":
        _list()
    elif a.cmd == "run":
        return _run(a, ap)
    elif a.cmd == "score":
        _score(a.run_dirs, a.out, a.truth)
    elif a.cmd == "compare":
        _compare(a, ap)
    elif a.cmd == "reset":
        stack.reset()
    elif a.cmd == "certs":
        certs.init_ca()
        print("provider cert valid until", certs.issue_provider_cert())
    return 0


if __name__ == "__main__":
    sys.exit(main())
