#!/usr/bin/env python3
"""Explicitly run one instrumented lab rollback; see docs/M5_DEMO.md."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def lab_lock_path() -> Path:
    project_key = hashlib.sha256(b"pager").hexdigest()
    return Path("/tmp") / f"pager-campaign-{os.getuid()}-{project_key}.lock"  # noqa: S108


def verify_lock(fd: int) -> None:
    info = os.fstat(fd)
    path_info = lab_lock_path().lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or not stat.S_ISREG(path_info.st_mode)
        or info.st_uid != os.getuid()
        or path_info.st_uid != os.getuid()
        or (info.st_dev, info.st_ino) != (path_info.st_dev, path_info.st_ino)
    ):
        raise RuntimeError("invalid inherited lab lock")
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise RuntimeError("another campaign or demo holds the pager lab lock") from exc


@contextmanager
def lab_lock() -> Iterator[int]:
    """Share the benchmark campaign's project lock across worktrees."""
    fd = os.open(lab_lock_path(), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a") as lock:
        verify_lock(lock.fileno())
        yield lock.fileno()


def validate_prices(
    path: Path, providers: tuple[str, ...], request_bound: float, max_request_bytes: int
) -> bytes:
    from build_site import has_secret

    data = path.read_bytes()
    if len(data) > 2_000_000 or has_secret(data):
        raise ValueError("price snapshot exceeds limit or contains a secret")
    try:
        endpoints = json.loads(data)["models"]["z-ai/glm-5.3-flash"]["response"]["data"]["endpoints"]
        maxima = {
            "prompt": Decimal("0.000000099"),
            "completion": Decimal("0.00000018"),
            "input_cache_read": Decimal("0.000000042"),
        }
        for provider in providers:
            matches = [item for item in endpoints if str(item.get("provider_name", "")).lower() == provider]
            if not matches:
                raise ValueError(f"approved provider missing from price snapshot: {provider}")
            for endpoint in matches:
                for key, maximum in maxima.items():
                    price = Decimal(str(endpoint["pricing"][key]))
                    if not price.is_finite() or not 0 <= price <= maximum:
                        raise ValueError(f"provider price exceeds approved bound: {provider} {key}")
        if Decimal(max_request_bytes) * maxima["prompt"] + Decimal(4096) * maxima["completion"] > Decimal(
            str(request_bound)
        ):
            raise ValueError("request cost assumption is insufficient")
    except (InvalidOperation, KeyError, TypeError) as exc:
        raise ValueError("invalid provider price snapshot") from exc
    return data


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
        page.wait_for_timeout(700)  # Keep the review state readable in the saved recording.
        page.get_by_role("button", name="Approve rollback", exact=True).click()
        page.get_by_text("decision recorded", exact=True).wait_for()
        page.wait_for_timeout(1000)
        page.screenshot(path=str(output / "automated-operator-approval.png"))
        context.close()
        browser.close()


class GuardedModel:
    """Reserve each model call in the campaign's durable budget ledger."""

    def __init__(self, model: Any, ledger: Any, bound: float, providers: tuple[str, ...]) -> None:
        self.model, self.ledger, self.bound = model, ledger, bound
        self.name = model.name
        self.effort = model.effort
        self.providers = providers
        self.max_tokens = model.max_tokens
        self.max_attempts = 1
        self.provider_key = ",".join(providers)

    def create(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        request_id = self.ledger.reserve(self.bound, self.provider_key)
        try:
            response: dict[str, Any] = self.model.create(system, messages, tools)
        except BaseException as exc:
            self.ledger.settle(request_id, None, http_402=getattr(exc, "status_code", None) == 402)
            if getattr(exc, "status_code", None) == 429:
                self.ledger.observe(True, self.provider_key)
            raise
        self.ledger.observe(False, self.provider_key)
        cost = (response.get("usage") or {}).get("cost_usd")
        self.ledger.settle(
            request_id, float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None
        )
        return response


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
    parser.add_argument("--model", choices=["z-ai/glm-5.3-flash"], default="z-ai/glm-5.3-flash")
    parser.add_argument("--providers", default="morph,relace,darkbloom")
    parser.add_argument("--allow-budget-exhausted", action="store_true")
    parser.add_argument("--reserve-final-seconds", type=float, default=0)
    parser.add_argument("--browser-python", default="python3", help="Python with Playwright installed")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--chromium", default=os.environ.get("PAGER_DEMO_CHROMIUM", "/usr/bin/chromium"))
    parser.add_argument("--max-request-bytes", type=int, default=98304)
    parser.add_argument("--request-cost-bound", type=float, default=0.011)
    parser.add_argument("--total-cost-cap", type=float, default=0.33)
    parser.add_argument("--worker", nargs=2, metavar=("DB", "ACTION"), help=argparse.SUPPRESS)
    parser.add_argument("--lock-fd", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--price-snapshot", type=Path, default=ROOT / "runtime/provider-prices-20261114.json")
    parser.add_argument(
        "--browser-worker",
        nargs=4,
        metavar=("URL", "TOKEN_FILE", "OUTPUT", "CHROMIUM"),
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args()
    if args.worker:
        if args.lock_fd is None:
            with lab_lock():
                crash_worker(*args.worker)
        else:
            verify_lock(args.lock_fd)
            crash_worker(*args.worker)
        return 0
    if args.lock_fd is not None:
        parser.error("--lock-fd is reserved for the execution worker")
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
    if not args.out:
        parser.error("--automated-demo requires --out")
    if args.backend != "openrouter":
        parser.error("the demo currently supports the bounded OpenRouter client only")
    import math

    if (
        not math.isfinite(args.request_cost_bound)
        or args.request_cost_bound < 0.011
        or not math.isfinite(args.total_cost_cap)
        or not 0 < args.total_cost_cap <= 0.33
    ):
        parser.error("request bound must be at least $0.011 and total cap must be at most $0.33")
    if not math.isfinite(args.reserve_final_seconds) or not 0 <= args.reserve_final_seconds < 120:
        parser.error("finalization reserve must be finite and in [0, 120) seconds")
    if not 1 <= args.max_request_bytes <= 98304:
        parser.error("request envelope must be between 1 and 98304 bytes")
    providers = tuple(args.providers.split(","))
    if (
        not providers
        or len(set(providers)) != len(providers)
        or any(provider not in {"morph", "relace", "darkbloom"} for provider in providers)
    ):
        parser.error("providers must be a unique ordered selection of morph,relace,darkbloom")
    price_bytes = validate_prices(
        args.price_snapshot, providers, args.request_cost_bound, args.max_request_bytes
    )
    bounds = (args.request_cost_bound, args.total_cost_cap)
    from pageragent.graph import Budget
    from pageragent.openrouter import OpenRouterModel

    budget = Budget(
        max_llm_calls=30,
        max_request_bytes=args.max_request_bytes,
        max_request_cost_usd=bounds[0],
        max_cost_usd=bounds[1],
        reserve_final_seconds=args.reserve_final_seconds,
    )
    model = OpenRouterModel(
        args.model,
        effort="medium",
        providers=providers,
        max_tokens=4096,
        max_attempts=1,
        allow_provider_fallbacks=True,
    )
    with lab_lock() as lock_fd:
        return run_demo(args, budget, providers, model, lock_fd, price_bytes)


def run_demo(
    args: Any, budget: Any, providers: tuple[str, ...], model: Any, lock_fd: int, price_bytes: bytes
) -> int:
    out = args.out.resolve()
    if not out.is_relative_to((ROOT / "runs").resolve()) or out == (ROOT / "runs").resolve():
        raise ValueError("--out must name a new directory under runs/")
    out.mkdir(parents=True, exist_ok=False)
    (out / "provider_prices.json").write_bytes(price_bytes)
    private_root = ROOT / "runtime"
    private_root.mkdir(exist_ok=True)
    operator_temp = tempfile.TemporaryDirectory(prefix="pager-demo-", dir=private_root)
    db = Path(operator_temp.name) / "actions.db"
    from pageragent.__main__ import investigate
    from pagerbench import runner, stack
    from pagerbench.campaign import BudgetLedger
    from pagerops.__main__ import LabRollback
    from pagerops.actions import Actions
    from pagerops.proposal import excerpt, propose_from_report
    from pagerops.web import review_row

    ledger = BudgetLedger(out / "budget.sqlite", args.total_cost_cap)
    guarded_model = GuardedModel(model, ledger, args.request_cost_bound, providers)

    def callback(alerts: list[dict[str, Any]], agent_out: Path, incident_id: str) -> dict[str, Any]:
        summary: dict[str, Any] = {"automated_approval": True}
        try:
            state = investigate(
                alerts,
                agent_out,
                incident_id,
                guarded_model,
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
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--worker",
                    str(db),
                    action,
                    "--lock-fd",
                    str(lock_fd),
                ],
                pass_fds=(lock_fd,),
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
            "graph_budget": asdict(budget),
            "ledger_cap_usd": args.total_cost_cap,
            "deadline_s": 120,
            "allow_budget_exhausted": args.allow_budget_exhausted,
            "max_tokens": 4096,
            "max_attempts": 1,
            "allow_provider_fallbacks": True,
            "provider_allowlist": providers,
            "provider_prices_sha256": hashlib.sha256(price_bytes).hexdigest(),
        },
    )
    try:
        result = runner.run_incident(spec, out, hold_s=0, detect_timeout_s=300, agent=callback)
    finally:
        ledger.close()
        operator_temp.cleanup()
    print(json.dumps(asdict(result), indent=2))
    return (
        0 if result.status == "detected" and result.agent and result.agent.get("status") == "completed" else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
