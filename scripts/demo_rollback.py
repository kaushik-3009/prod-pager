#!/usr/bin/env python3
"""Explicitly run one instrumented lab rollback; see docs/M5_DEMO.md."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def browser_approve(url: str, token_path: Path, output: Path, chromium: str) -> None:
    # Run with a Python installation that has Playwright. Do not log token or URL fragment.
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True, executable_path=chromium, args=["--no-sandbox", "--disable-dev-shm-usage"]
        )
        context = browser.new_context(record_video_dir=str(output / "operator-video"))
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded")
        page.locator("#token").fill(token_path.read_text())
        page.locator("#load").click()
        page.get_by_text("Actions loaded", exact=True).wait_for()
        page.locator("#principal").fill("automated demo operator")
        page.get_by_role("button", name="Approve rollback", exact=True).click()
        page.get_by_text("decision recorded", exact=True).wait_for()
        page.screenshot(path=str(output / "automated-operator-approval.png"))
        context.close()
        browser.close()


def crash_worker(db: str, action_id: str) -> None:
    from pagerops.__main__ import LabRollback
    from pagerops.actions import Actions

    class CrashAfterWrite(LabRollback):
        def apply(self, action: dict[str, Any]) -> None:
            super().apply(action)
            os._exit(77)  # after Docker and ledger success, before SQLite completion

    Actions(db).execute(action_id, CrashAfterWrite(), execute=True)
    raise RuntimeError("injected process termination was not reached")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--automated-demo", action="store_true", help="run a real fault and model call")
    parser.add_argument("--out", type=Path, help="new output directory under runs/")
    parser.add_argument("--backend", default="openrouter")
    parser.add_argument("--model", required=False)
    parser.add_argument("--providers", default="morph")
    parser.add_argument("--allow-budget-exhausted", action="store_true")
    parser.add_argument("--browser-python", default="python3", help="Python with Playwright installed")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--chromium", default=os.environ.get("PAGER_DEMO_CHROMIUM", "/usr/bin/chromium"))
    parser.add_argument("--request-cost-bound", type=float)
    parser.add_argument("--total-cost-cap", type=float)
    parser.add_argument("--worker", nargs=2, metavar=("DB", "ACTION"), help=argparse.SUPPRESS)
    parser.add_argument(
        "--browser-worker",
        nargs=4,
        metavar=("URL", "TOKEN_FILE", "OUTPUT", "CHROMIUM"),
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args()
    if args.worker:
        crash_worker(*args.worker)
        return 0
    if args.browser_worker:
        try:
            browser_approve(
                args.browser_worker[0],
                Path(args.browser_worker[1]),
                Path(args.browser_worker[2]),
                args.browser_worker[3],
            )
        except Exception:  # noqa: BLE001 - avoid logging browser input or token
            print("Browser approval failed", file=sys.stderr)
            return 1
        return 0
    if not args.automated_demo:
        parser.print_help()
        return 0
    if not args.out or not args.model:
        parser.error("--automated-demo requires --out and --model")
    if args.backend != "openrouter":
        parser.error("the demo currently supports the bounded OpenRouter client only")
    known_bounds = {"anthropic/claude-haiku-5.5": (0.015, 0.45), "z-ai/glm-5.3-flash": (0.01, 0.30)}
    if (args.request_cost_bound is None) != (args.total_cost_cap is None):
        parser.error("provide both --request-cost-bound and --total-cost-cap")
    bounds = (
        (args.request_cost_bound, args.total_cost_cap)
        if args.request_cost_bound is not None
        else known_bounds.get(args.model)
    )
    if bounds is None:
        parser.error("unknown model: provide --request-cost-bound and --total-cost-cap")
    from pageragent.graph import Budget
    from pageragent.openrouter import OpenRouterModel

    budget = Budget(
        max_llm_calls=30, max_request_bytes=65536, max_request_cost_usd=bounds[0], max_cost_usd=bounds[1]
    )
    providers = tuple(args.providers.split(","))
    model = OpenRouterModel(args.model, effort="medium", providers=providers, max_tokens=4096, max_attempts=1)
    out = args.out.resolve()
    if not out.is_relative_to((ROOT / "runs").resolve()) or out == (ROOT / "runs").resolve():
        parser.error("--out must name a new directory under runs/")
    out.mkdir(parents=True, exist_ok=False)
    private_root = ROOT / "runtime"
    private_root.mkdir(exist_ok=True)
    operator_temp = tempfile.TemporaryDirectory(prefix="pager-demo-", dir=private_root)
    db = Path(operator_temp.name) / "actions.db"
    from pageragent.__main__ import investigate
    from pagerbench import runner, stack
    from pagerops.__main__ import LabRollback
    from pagerops.actions import Actions
    from pagerops.proposal import excerpt, propose_from_report
    from pagerops.web import review_row

    def callback(alerts: list[dict[str, Any]], agent_out: Path, incident_id: str) -> dict[str, Any]:
        summary: dict[str, Any] = {"automated_approval": True}
        try:
            state = investigate(
                alerts,
                agent_out,
                incident_id,
                model,
                budget=budget,
                checkpoint=agent_out / "checkpoint.sqlite",
                deadline_s=120,
            )
            summary["investigation_status"] = state["status"]
            summary["root_cause"] = state["report"]["root_cause"] if state["report"] else None
            store = Actions(db)
            action = propose_from_report(
                store,
                LabRollback(),
                agent_out / "report.json",
                agent_out / "transcript.jsonl",
                agent_out / "run.json",
                args.allow_budget_exhausted,
            )
            summary["action_id"] = action
            if json.loads(store.get(action)["payload"])["target"] != "orders":
                raise ValueError("report proposed a service other than orders; no action taken")
            with (out / "web-server.log").open("w") as server_log:
                server = subprocess.Popen(
                    [sys.executable, "-m", "pagerops", "--db", str(db), "serve", "--port", str(args.port)],
                    stdout=server_log,
                    stderr=server_log,
                )
                try:
                    # Wait for the server to bind; the token never enters an argument or log.
                    import urllib.error
                    import urllib.request

                    url = f"http://127.0.0.1:{args.port}/"
                    for _ in range(50):
                        if server.poll() is not None:
                            raise RuntimeError("approval page exited; see web-server.log")
                        try:
                            with urllib.request.urlopen(url, timeout=1):
                                break
                        except (OSError, urllib.error.URLError):
                            time.sleep(0.1)
                    else:
                        raise RuntimeError("approval page did not start")
                    with (out / "browser.log").open("w") as browser_log:
                        subprocess.run(
                            [
                                args.browser_python,
                                str(Path(__file__).resolve()),
                                "--browser-worker",
                                url,
                                str(db) + ".web-token",
                                str(out),
                                args.chromium,
                            ],
                            check=True,
                            stdout=browser_log,
                            stderr=browser_log,
                            timeout=60,
                        )
                finally:
                    server.terminate()
                    server.wait(timeout=10)
            summary["approval"] = {k: store.get(action)[k] for k in ("status", "principal", "uid", "os_user")}
            (out / "before-rollback.json").write_text(json.dumps(runner.snapshot(), indent=2))
            worker = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "--worker", str(db), action],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=240,
                check=False,
            )
            (out / "crash-worker.log").write_text(excerpt(worker.stdout, 10000))
            summary["worker_exit_code"] = worker.returncode
            summary["post_crash_status"] = store.get(action)["status"]
            if worker.returncode != 77 or summary["post_crash_status"] != "executing":
                raise RuntimeError("worker did not stop at the intended crash point")
            store = Actions(db)  # restart against the persisted journal
            store.reconcile(action, LabRollback())
            summary["reconciled_status"] = store.get(action)["status"]
            try:
                store.execute(action, LabRollback(), execute=True)
            except ValueError as exc:
                summary["repeat_execute_rejected"] = str(exc)
            else:
                raise RuntimeError("duplicate execution unexpectedly succeeded")
            gate = stack.health_gate(timeout_s=300)
            summary["recovery_gate"] = asdict(gate)
            (out / "after-rollback.json").write_text(json.dumps(runner.snapshot(), indent=2))
            if not gate.ok:
                raise RuntimeError("recovery health gate did not pass")
            summary["status"] = "completed"
        except Exception as exc:  # noqa: BLE001 - preserve failure in demo artifacts
            summary["status"] = "failed"
            summary["error"] = excerpt(f"{type(exc).__name__}: {exc}", 1500)
        if db.exists():
            with Actions(db).connect() as journal:
                rows = [dict(row) for row in journal.execute("SELECT * FROM action_log ORDER BY seq")]
            for event in rows:
                if event["event"] == "proposed":
                    payload = json.loads(event["detail"])
                    event["detail"] = review_row({"payload": json.dumps(payload)})["payload"]
                else:
                    event["detail"] = excerpt(event["detail"], 1500)
            (out / "action-log.json").write_text(json.dumps(rows, indent=2))
            if summary.get("action_id"):
                row = review_row(Actions(db).get(summary["action_id"]))
                (out / "action.json").write_text(json.dumps(row, indent=2))
        (out / "demo.json").write_text(json.dumps(summary, indent=2))
        return summary

    spec = runner.IncidentSpec(
        index=0,
        fault_id="orders-bad-deploy-pricing",
        seed=1,
        load=stack.LoadProfile("medium", 20),
        inject_offset_s=0,
        noise=(),
    )
    runner.manifest(
        out,
        [spec],
        {
            "demo": "automated operator",
            "backend": args.backend,
            "model": args.model,
            "providers": providers,
            "budget": asdict(budget),
            "deadline_s": 120,
            "max_tokens": 4096,
            "max_attempts": 1,
        },
    )
    result = runner.run_incident(spec, out, hold_s=0, detect_timeout_s=300, agent=callback)
    print(json.dumps(asdict(result), indent=2))
    operator_temp.cleanup()
    return (
        0 if result.status == "detected" and result.agent and result.agent.get("status") == "completed" else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
