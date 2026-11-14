"""A single entry point for reports, advisory review, and lab tools."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any


def _heading(title: str) -> str:
    if sys.stdout.isatty() and "NO_COLOR" not in os.environ:
        return f"\033[1;36m{title}\033[0m"
    return title


def _prose(value: str, indent: str = "") -> str:
    width = max(40, shutil.get_terminal_size(fallback=(100, 24)).columns)
    return textwrap.fill(
        value,
        width=width,
        initial_indent=indent,
        subsequent_indent=" " * len(indent) if indent.endswith("• ") else indent,
        break_long_words=False,
        break_on_hyphens=False,
    )


def _usage(value: Any) -> tuple[str, str | None]:
    if not isinstance(value, dict):
        return "not recorded", None

    def item(key: str) -> str:
        result = value.get(key)
        if key == "cost_usd" and isinstance(result, (int, float)) and not isinstance(result, bool):
            return f"{result:.8f}"
        return str(result) if result is not None else "not recorded"

    summary = (
        f"calls {item('llm_calls')} · tools {item('tool_calls')} · "
        f"input {item('input_tokens')} · cached {item('cache_read_input_tokens')} · "
        f"output {item('output_tokens')} · cost USD {item('cost_usd')}"
    )
    calls = value.get("model_calls")
    routes = []
    if isinstance(calls, list):
        for call in calls:
            if isinstance(call, dict):
                model, provider = call.get("model"), call.get("provider")
                if model or provider:
                    route = f"{model or 'unknown model'} / {provider or 'unknown provider'}"
                    if route not in routes:
                        routes.append(route)
    return summary, ", ".join(routes) if routes else None


def _report(path: Path, *, as_json: bool) -> int:
    from pageragent.schema import IncidentReport

    report_path = path / "report.json" if path.is_dir() else path
    try:
        report = IncidentReport.model_validate_json(report_path.read_bytes()).model_dump(mode="json")
        run_path = report_path.parent / "run.json"
        run = json.loads(run_path.read_text()) if run_path.exists() else {}
        if not isinstance(run, dict):
            raise ValueError("run.json must contain an object")
    except (OSError, ValueError) as exc:
        print(f"Cannot read report: {exc}", file=sys.stderr)
        return 1
    result = {"report": report, "run": run}
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    root = report["root_cause"]
    remediation = report["remediation"]
    print(_heading("PAGER  /  INCIDENT REPORT"))
    print(f"\n{_prose(report['summary'])}\n")
    print(f"{'Root cause':<14} {root['service']} · {root['mechanism']}")
    print(f"{'Confidence':<14} {report['confidence']}")
    print(f"{'Status':<14} {run.get('status', 'not recorded')}")
    usage, routes = _usage(run.get("usage"))
    print(_prose(f"Usage          {usage}"))
    if routes:
        print(_prose(f"Models         {routes}"))
    print(f"\n{_prose(root['explanation'])}")
    if report["timeline"]:
        print(f"\n{_heading('TIMELINE')}")
        for entry in report["timeline"]:
            print(_prose(f"{entry['ts']}  {entry['event']}", "  "))
    print(f"\n{_heading('EVIDENCE & HYPOTHESES')}")
    for hypothesis in report["hypotheses"]:
        print(f"  {hypothesis['status']:<10} {hypothesis['service']} · {hypothesis['mechanism']}")
        print(_prose(hypothesis["statement"], "             "))
        print(
            f"             for: {', '.join(hypothesis['evidence_for']) or 'none'}"
            f"  |  against: {', '.join(hypothesis['evidence_against']) or 'none'}"
        )
    print(f"\n{_heading('UNCERTAINTY')}")
    for unknown in report["unknowns"] or ["No unknowns recorded."]:
        print(_prose(unknown, "  • "))
    print(f"\n{_heading('REMEDIATION  /  PROPOSAL ONLY')}")
    print(f"  {remediation['action_type']} → {remediation['target']}")
    print(_prose(remediation["rationale"], "  "))
    print(f"  Evidence: {', '.join(remediation['evidence_refs']) or 'none'}")
    if remediation["params"]:
        print(f"  Parameters: {json.dumps(remediation['params'], ensure_ascii=False)}")
    print("  Proposed for human review; this command does not execute the action.")
    print(f"\n{_heading('NEXT STEPS')}")
    print("  Inspect the referenced evidence in the investigation artifacts.")
    print("  Use pager review --help to prepare an optional advisory review.")
    print("  Use pager report <path> --json to export the report and recorded run metadata.")
    return 0


def _review(args: argparse.Namespace) -> int:
    from pageragent import decision

    try:
        decision.run(args.agent_dir, args.out, live=args.live, max_cost_usd=args.max_cost_usd)
        if args.live:
            result: dict[str, Any] = json.loads((args.out / "review.json").read_text())
            result["status"] = "review_created"
        else:
            result = {"status": "request_created", "live": False, "advisory_only": True}
        result["output_dir"] = str(args.out)
    except Exception as exc:  # noqa: BLE001 - avoid leaking provider response or credentials
        print(
            f"Decision review failed ({type(exc).__name__}); see local request journal if created",
            file=sys.stderr,
        )
        return 1
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(_heading("PAGER  /  ADVISORY REVIEW"))
        print("Live review created." if args.live else "Offline request created; no model call made.")
        if args.live:
            print(f"Assessment: {result['assessment']}")
            print(f"Usage: {json.dumps(result['usage'], ensure_ascii=False)}")
        print(f"Output: {args.out}\nAdvisory only; this does not approve or execute remediation.")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "benchmark":
        benchmark = argparse.ArgumentParser(
            prog="pager benchmark",
            description="Choose a benchmark profile. Execution may incur charges and change the local lab.",
            epilog="reference20 runs the matched MiMo harness; legacy delegates pagerbench, whose "
            "campaign defaults can call Anthropic and GLM. Pass profile arguments after --.",
        )
        benchmark.add_argument("--execute", action="store_true", help="run the explicitly selected profile")
        benchmark.add_argument("--profile", choices=("reference20", "legacy"), help="benchmark profile")
        if len(argv) == 1:
            benchmark.print_help()
            return 0
        options, rest = benchmark.parse_known_args(argv[1:])
        if not options.execute:
            benchmark.print_help()
            return 0
        if not options.profile:
            benchmark.error("--execute requires an explicit --profile")
        if rest and rest[0] == "--":
            rest = rest[1:]
        if options.profile == "reference20":
            script = Path(__file__).resolve().parents[2] / "scripts" / "run_reference_campaign.py"
            if not script.is_file():
                print(
                    "reference20 requires a source checkout with scripts/run_reference_campaign.py",
                    file=sys.stderr,
                )
                return 1
            return subprocess.run([sys.executable, str(script), "--execute", *rest], check=False).returncode
        if not rest:
            benchmark.error("legacy profile requires a pagerbench command after --")
        return subprocess.run([sys.executable, "-m", "pagerbench", *rest], check=False).returncode
    if argv and argv[0] == "investigate":
        forwarded = argv[1:]
        if any(arg in ("-h", "--help") for arg in forwarded):
            print(
                "Pager defaults: OpenRouter z-ai/glm-5.3-flash, with allowlisted provider fallback "
                "in order morph, relace, darkbloom. Explicit backend, model or provider options "
                "select their own settings. Model calls may incur charges.\n",
                flush=True,
            )

        def supplied(flag: str) -> bool:
            return any(arg == flag or arg.startswith(flag + "=") for arg in forwarded)

        defaults: list[str] = []
        if not supplied("--backend"):
            defaults += ["--backend", "openrouter"]
            if not supplied("--model"):
                defaults += ["--model", "z-ai/glm-5.3-flash"]
            if not supplied("--providers") and not supplied("--model"):
                defaults += ["--providers", "morph,relace,darkbloom"]
                if not supplied("--allow-provider-fallbacks"):
                    defaults += ["--allow-provider-fallbacks"]
        return subprocess.run(
            [sys.executable, "-m", "pageragent", "investigate", *defaults, *forwarded], check=False
        ).returncode
    if argv and argv[0] == "ops":
        return subprocess.run([sys.executable, "-m", "pagerops", *argv[1:]], check=False).returncode

    parser = argparse.ArgumentParser(
        prog="pager",
        description="Investigate an incident, inspect the report, and review its evidence.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Start with an existing investigation (no model call):
  pager report <agent-dir>                   Read the report
  pager report <agent-dir> --json > report-export.json
  pager review --agent-dir <agent-dir> --out <new-review-dir>

To investigate a new alert group, see pager investigate --help. Investigations
are read-only but model calls may incur charges. Review prepares an offline
request by default; --live makes a potentially billable advisory model call.
Review does not approve or execute remediation. Benchmark and ops commands
can change the local lab. Use each command's --help for its options.""",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    report = sub.add_parser(
        "report",
        help="read or export an existing report (no model call)",
        description="Read an existing incident report and its recorded run metadata without a model call.",
    )
    report.add_argument("path", type=Path, help="report.json or its investigation directory")
    report.add_argument("--json", action="store_true", help="emit report and recorded run metadata as JSON")
    review = sub.add_parser(
        "review",
        help="create an advisory evidence review",
        description="Prepare an optional Liquid evidence review after an investigation. "
        "By default this writes an offline request without a model call. "
        "The review is advisory and cannot approve or execute remediation.",
    )
    review.add_argument("--agent-dir", type=Path, required=True, help="investigation directory")
    review.add_argument("--out", type=Path, required=True, help="new, separate output directory")
    review.add_argument("--live", action="store_true", help="make one potentially billable model request")
    review.add_argument("--max-cost-usd", type=float, default=0.005, help="conditional request cost cap")
    review.add_argument("--json", action="store_true", help="emit result metadata as JSON")
    sub.add_parser("investigate", help="investigate alerts (read-only; model calls may incur charges)")
    sub.add_parser("benchmark", help="run benchmark tools (may change the local lab)")
    sub.add_parser("ops", help="run local operator tools (may change the local lab)")
    args = parser.parse_args(argv)
    if args.command == "report":
        return _report(args.path, as_json=args.json)
    if args.command == "review":
        return _review(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
