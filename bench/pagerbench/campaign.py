"""Paired live-fault campaign. Fault truth is copied only after investigations finish."""

from __future__ import annotations

import fcntl
import functools
import hashlib
import inspect
import json
import math
import multiprocessing
import os
import random
import shutil
import signal
import sqlite3
import time
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import runner, sh
from .faults.catalog import ALL, BY_ID

EXCLUSIONS = {
    "notifications-memory-leak": "host memory and OOM behavior varies",
    "inventory-cpu-throttled": "requires calibrated cgroup CPU limits",
    "noisy-neighbor-redis": "host scheduling and CPU calibration varies",
    "db-missing-index": "known not to page on this host",
    "db-heavy-query": "host CPU calibration and database headroom vary",
    "redis-paused": "requires host container pause capability",
}
WORKER_WATCHDOG_GRACE_S = 30
PORTABLE_FAULTS = [f.id for f in ALL if f.id not in EXCLUSIONS]
CONDITIONS: list[dict[str, Any]] = [
    {
        "id": f"{model_id}-{strategy}",
        "backend": "openrouter",
        "model": model,
        "providers": provider,
        "strategy": "single_prompt" if strategy == "single_prompt" else "tool_agent",
        "runbooks": strategy != "no_runbooks",
        "effort": "medium",
        "max_completion_tokens": 4096,
    }
    for model_id, model, provider in (
        ("glm", "z-ai/glm-5.3-flash", "morph"),
        ("claude", "anthropic/claude-haiku-5.5", "anthropic"),
    )
    for strategy in ("tool_agent", "single_prompt", "no_runbooks")
]


class BudgetLedger:
    """Reserve before each request; unknown costs retain their reservation.

    A 402 blocks future reservations. Requests already reserved may still reach
    the provider; the campaign stops subsequent waves after those workers finish.
    """

    def __init__(self, path: Path, limit_usd: float) -> None:
        if not math.isfinite(limit_usd) or limit_usd <= 0:
            raise ValueError("budget must be positive")
        self.limit_usd = limit_usd
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS requests (id INTEGER PRIMARY KEY, "
            "bound REAL NOT NULL, charge REAL NOT NULL, state TEXT NOT NULL, provider TEXT NOT NULL)"
        )
        if "provider" not in {r[1] for r in self.db.execute("PRAGMA table_info(requests)")}:
            self.db.execute("ALTER TABLE requests ADD COLUMN provider TEXT NOT NULL DEFAULT 'legacy_unknown'")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS provider_circuit (provider TEXT PRIMARY KEY, "
            "failures INTEGER NOT NULL)"
        )
        self.db.executemany(
            "INSERT OR IGNORE INTO provider_circuit VALUES (?, 0)", [("morph",), ("anthropic",)]
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS campaign_stop "
            "(id INTEGER PRIMARY KEY CHECK(id=1), reason TEXT NOT NULL)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS campaign_stop_events "
            "(id INTEGER PRIMARY KEY, timestamp REAL NOT NULL, event TEXT NOT NULL, detail TEXT NOT NULL)"
        )
        self.db.commit()

    def reserve(self, bound: float, provider: str = "morph") -> int:
        if not math.isfinite(bound) or bound <= 0:
            raise ValueError("request bound must be positive")
        self.db.execute("BEGIN IMMEDIATE")
        if self.stop_reason():
            self.db.rollback()
            raise RuntimeError("provider HTTP 402")
        self.db.execute("INSERT OR IGNORE INTO provider_circuit VALUES (?, 0)", (provider,))
        circuit = self.db.execute(
            "SELECT failures FROM provider_circuit WHERE provider = ?", (provider,)
        ).fetchone()
        if circuit and circuit[0] >= 3:
            self.db.rollback()
            raise RuntimeError("provider 429 circuit open")
        total = float(self.db.execute("SELECT COALESCE(SUM(charge), 0) FROM requests").fetchone()[0])
        if total + bound > self.limit_usd + 1e-9:
            self.db.rollback()
            raise RuntimeError("campaign budget exhausted")
        cur = self.db.execute(
            "INSERT INTO requests(bound, charge, state, provider) VALUES (?, ?, 'reserved', ?)",
            (bound, bound, provider),
        )
        self.db.commit()
        assert cur.lastrowid is not None
        return cur.lastrowid

    def settle(self, request_id: int, actual: float | None, *, http_402: bool = False) -> None:
        self.db.execute("BEGIN IMMEDIATE")
        row = self.db.execute("SELECT bound, state FROM requests WHERE id = ?", (request_id,)).fetchone()
        if row is None or row[1] != "reserved":
            self.db.rollback()
            raise ValueError("unknown or already settled reservation")
        if http_402 and actual is not None:
            self.db.rollback()
            raise ValueError("HTTP 402 requires an unknown reservation")
        # A price exceeding the conditional bound invalidates the cap; retain it
        # and raise so the caller opens the circuit rather than hiding the excess.
        if actual is not None and math.isfinite(actual) and actual >= 0:
            self.db.execute(
                "UPDATE requests SET charge = ?, state = ? WHERE id = ?",
                (actual, "measured" if actual <= row[0] else "bound_exceeded", request_id),
            )
        else:
            self.db.execute("UPDATE requests SET state = 'unknown' WHERE id = ?", (request_id,))
        if http_402:
            self.db.execute("INSERT OR IGNORE INTO campaign_stop VALUES (1, 'provider HTTP 402')")
            self.db.execute(
                "INSERT INTO campaign_stop_events(timestamp,event,detail) VALUES (?, 'stop', ?)",
                (time.time(), f"provider HTTP 402; request {request_id}"),
            )
        self.db.commit()
        if actual is not None and actual > row[0]:
            self.db.execute("UPDATE provider_circuit SET failures = 3")
            self.db.commit()
            raise RuntimeError("actual request cost exceeds assumed bound")

    def observe(self, rate_limited: bool, provider: str = "morph") -> None:
        self.db.execute("INSERT OR IGNORE INTO provider_circuit VALUES (?, 0)", (provider,))
        self.db.execute(
            "UPDATE provider_circuit SET failures = CASE WHEN failures >= 3 THEN failures "
            "WHEN ? THEN failures + 1 ELSE 0 END "
            "WHERE provider = ?",
            (rate_limited, provider),
        )
        self.db.commit()

    def stopped(self, minimum_request_cost: float = 0.01) -> bool:
        open_count = self.db.execute("SELECT COUNT(*) FROM provider_circuit WHERE failures >= 3").fetchone()[
            0
        ]
        total = self.db.execute("SELECT COALESCE(SUM(charge), 0) FROM requests").fetchone()[0]
        return bool(
            self.stop_reason() or open_count >= 2 or total + minimum_request_cost > self.limit_usd + 1e-9
        )

    def stop_reason(self) -> str | None:
        row = self.db.execute("SELECT reason FROM campaign_stop WHERE id=1").fetchone()
        return str(row[0]) if row else None

    def acknowledge_402(self, reason: str) -> None:
        if not reason.strip():
            raise ValueError("acknowledgement reason must not be empty")
        self.db.execute("BEGIN IMMEDIATE")
        if self.stop_reason() != "provider HTTP 402":
            self.db.rollback()
            raise ValueError("no HTTP 402 stop to acknowledge")
        self.db.execute("DELETE FROM campaign_stop WHERE id=1")
        self.db.execute(
            "INSERT INTO campaign_stop_events(timestamp,event,detail) VALUES (?, 'acknowledge', ?)",
            (time.time(), reason.strip()),
        )
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    def provider_available(self, provider: str) -> bool:
        row = self.db.execute(
            "SELECT failures FROM provider_circuit WHERE provider = ?", (provider,)
        ).fetchone()
        return not row or row[0] < 3


AgentFactory = Callable[[dict[str, Any], BudgetLedger], runner.AgentFn]


def _safe_factory(condition: dict[str, Any], ledger: BudgetLedger) -> runner.AgentFn:
    from .__main__ import _claude_agent

    bound = float(condition["max_request_cost_usd"])
    cfg = {**condition}

    def wrap(model: Any) -> Any:
        model.max_attempts = condition["http_attempts_per_call"]
        model.max_tokens = condition["max_completion_tokens"]
        model.allow_provider_fallbacks = condition.get("provider_fallbacks", False)

        class Guard:
            name = model.name
            effort = getattr(model, "effort", None)
            providers = getattr(model, "providers", None)
            max_tokens = condition["max_completion_tokens"]
            max_attempts = condition["http_attempts_per_call"]

            def create(
                self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
            ) -> dict[str, Any]:
                payload = json.dumps(
                    {"system": system, "messages": messages, "tools": tools}, ensure_ascii=False
                ).encode()
                if len(payload) > condition["max_request_bytes"]:
                    raise RuntimeError("campaign request exceeds byte cap")
                request_id = ledger.reserve(bound, condition["providers"])
                try:
                    response: dict[str, Any] = model.create(system, messages, tools)
                except BaseException as exc:
                    ledger.settle(request_id, None, http_402=getattr(exc, "status_code", None) == 402)
                    if getattr(exc, "status_code", None) == 429:
                        ledger.observe(True, condition["providers"])
                    raise
                ledger.observe(False, condition["providers"])
                usage = response.get("usage") or {}
                cost = usage.get("cost_usd")
                ledger.settle(
                    request_id,
                    float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None,
                )
                return response

        return Guard()

    return _claude_agent(cfg, model_transform=wrap)


def _condition_worker(
    condition: dict[str, Any],
    alerts: list[dict[str, Any]],
    path: Path,
    incident_id: str,
    ledger_path: Path,
    budget_usd: float,
) -> None:
    """One condition per spawned process; no inherited SQLite connection."""
    started = time.time()
    result: dict[str, Any]
    ledger = BudgetLedger(ledger_path, budget_usd)
    try:
        if not ledger.provider_available(condition["providers"]):
            result = {
                "status": "unavailable",
                "invocation_observed": False,
                "error": "provider circuit open; no model request made",
            }
        else:
            result = _safe_factory(condition, ledger)(alerts, path, incident_id)
    except BaseException as exc:  # noqa: BLE001 - preserve interrupted worker outcomes
        result = {
            "status": "cancelled" if isinstance(exc, KeyboardInterrupt) else "crashed",
            "error": f"{type(exc).__name__}: {exc}",
        }
    finally:
        ledger.close()
    result["campaign_timing"] = {"started_at": started, "finished_at": time.time()}
    temporary = path / "campaign_worker.tmp"
    temporary.write_text(json.dumps(result))
    temporary.replace(path / "campaign_worker.json")


def _parallel_wave(
    wave: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
    incident_id: str,
    out_dir: Path,
    name: str,
    ledger_path: Path,
    budget_usd: float,
    *,
    setup_grace_s: float = WORKER_WATCHDOG_GRACE_S,
    worker_target: Any = _condition_worker,
) -> tuple[dict[str, dict[str, Any]], bool]:
    ctx = multiprocessing.get_context("spawn")
    workers: list[tuple[dict[str, Any], Path, Any]] = []
    cancelled = False
    deadlines: dict[str, float] = {}
    timed_out: set[str] = set()
    try:
        for condition in wave:
            path = out_dir / "conditions" / condition["id"] / "incidents" / name / "agent"
            path.mkdir(parents=True, exist_ok=True)
            process = ctx.Process(
                target=worker_target,
                args=(condition, alerts, path, incident_id + "-" + condition["id"], ledger_path, budget_usd),
            )
            process.start()
            workers.append((condition, path, process))
            deadlines[condition["id"]] = (
                time.monotonic() + float(condition.get("deadline_s", 120)) + setup_grace_s
            )
        while any(process.is_alive() for _, _, process in workers):
            for condition, path, process in workers:
                process.join(0.1)
                if process.is_alive() and time.monotonic() >= deadlines[condition["id"]]:
                    timed_out.add(condition["id"])
                    process.terminate()
                    process.join(5)
                    if process.is_alive():
                        process.kill()
                        process.join()
                result_path = path / "campaign_worker.json"
                if (
                    condition["id"] not in timed_out
                    and result_path.exists()
                    and json.loads(result_path.read_text()).get("status") == "cancelled"
                ):
                    cancelled = True
            if cancelled:
                break
    except KeyboardInterrupt:
        cancelled = True
    except BaseException:
        cancelled = True
        raise
    finally:
        if cancelled:
            for _, _, process in workers:
                if process.is_alive():
                    process.terminate()
        for _, _, process in workers:
            process.join(5 if cancelled else None)
            if process.is_alive():
                process.kill()
                process.join()
    summaries: dict[str, dict[str, Any]] = {}
    for condition, path, process in workers:
        result_path = path / "campaign_worker.json"
        summaries[condition["id"]] = (
            json.loads(result_path.read_text())
            if result_path.exists()
            else {
                "status": "cancelled" if cancelled else "crashed",
                "billing_uncertain": True,
                "error": f"worker exited without result (exit code {process.exitcode})",
            }
        )
    for condition_id in timed_out:
        summaries[condition_id].update(
            status="deadline_exceeded",
            billing_uncertain=True,
            error=f"worker exceeded investigation deadline plus {setup_grace_s:g}s setup grace",
        )
    cancelled = cancelled or any(result.get("status") == "cancelled" for result in summaries.values())
    return summaries, cancelled


def _tool_metadata(condition: dict[str, Any]) -> dict[str, str]:
    from pageragent import baseline, graph
    from pageragent.llm import ScriptedModel
    from pageragent.prompts import SYSTEM
    from pageragent.registry import build_tools

    tools = build_tools(runbooks=condition["runbooks"])
    registry = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]
    investigator = graph.Investigator(
        ScriptedModel([]), tools, SYSTEM, graph.Budget(), graph.Transcript(None)
    )
    definitions = investigator.tool_defs
    if condition["strategy"] == "single_prompt":
        definitions = [definition for definition in definitions if definition["name"] == graph.REPORT_TOOL]
    return {
        "tool_schema_sha256": hashlib.sha256(json.dumps(definitions, sort_keys=True).encode()).hexdigest(),
        "evidence_tool_registry_sha256": hashlib.sha256(
            json.dumps(registry, sort_keys=True).encode()
        ).hexdigest(),
        "baseline_source_sha256": hashlib.sha256(Path(baseline.__file__).read_bytes()).hexdigest(),
    }


def _condition_configs(
    max_llm_calls: int,
    deadline_s: float,
    parallel_conditions: int,
    conditions_override: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    conditions: list[dict[str, Any]] = [
        {**c, "max_llm_calls": max_llm_calls, "deadline_s": deadline_s}
        for c in (CONDITIONS if conditions_override is None else conditions_override)
    ]
    from pageragent.prompts import SYSTEM

    for condition in conditions:
        reserve = condition.get("reserve_final_seconds", 0)
        if (
            isinstance(reserve, bool)
            or not isinstance(reserve, (int, float))
            or not math.isfinite(reserve)
            or not 0 <= reserve < deadline_s
        ):
            raise ValueError("finalization reserve must be nonnegative and shorter than deadline")
        condition["reserve_final_seconds"] = reserve
        if conditions_override is None:
            bound = 0.01 if condition["model"] == "z-ai/glm-5.3-flash" else 0.015
            controls: dict[str, Any] = {
                "max_request_bytes": 65536,
                "max_request_cost_usd": bound,
                "max_cost_usd": max_llm_calls * bound,
                "http_attempts_per_call": 1,
            }
        else:
            controls = {
                k: condition.get(k)
                for k in (
                    "max_request_bytes",
                    "max_request_cost_usd",
                    "max_cost_usd",
                    "http_attempts_per_call",
                )
            }
            if (
                condition.get("backend") != "openrouter"
                or condition.get("model") != "xiaomi/mimo-v2.6-flash"
                or condition.get("providers") != "darkbloom,xiaomi,deepinfra"
                or condition.get("max_completion_tokens") != 4096
                or controls.get("max_request_bytes") != 65536
                or controls.get("max_request_cost_usd") != 0.011
                or not isinstance(controls.get("max_cost_usd"), (int, float))
                or not math.isclose(float(controls["max_cost_usd"]), 0.011 * max_llm_calls, rel_tol=1e-12)
                or controls.get("http_attempts_per_call") != 1
                or condition.get("strategy") not in ("tool_agent", "single_prompt")
                or type(condition.get("runbooks")) is not bool
                or condition.get("effort") != "medium"
            ):
                raise ValueError("unsupported MiMo condition or request controls")
        condition.update(
            observer_concurrency=parallel_conditions,
            **controls,
            prompt_sha256=hashlib.sha256(SYSTEM.encode()).hexdigest(),
            **_tool_metadata(condition),
            price_policy="conditional upper bounds from advertised rates and bounded local request envelope",
        )
        if conditions_override is not None:
            condition["provider_fallbacks"] = True
    ids = [c.get("id") for c in conditions]
    if (
        not conditions
        or any(not isinstance(x, str) or not x or Path(x).name != x or x in {".", ".."} for x in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("condition ids must be unique safe names")
    return conditions


def _campaign_locked[**P](func: Callable[P, dict[str, Any]]) -> Callable[P, dict[str, Any]]:
    @functools.wraps(func)
    def wrapped(*args: P.args, **kwargs: P.kwargs) -> dict[str, Any]:
        out = Path(inspect.signature(func).bind(*args, **kwargs).arguments["out_dir"]).resolve()
        # The project-wide lock also covers different context names that refer
        # to the same daemon. The second hash records the configured context
        # without placing a possibly credential-bearing host in the filename.
        project_key = hashlib.sha256(sh.PROJECT.encode()).hexdigest()
        context_key = hashlib.sha256(
            json.dumps([sh.PROJECT, os.environ.get("DOCKER_CONTEXT"), os.environ.get("DOCKER_HOST")]).encode()
        ).hexdigest()
        prefix = f"pager-campaign-{os.getuid()}"
        # Fixed location lets separate worktrees and differing TMPDIR values coordinate.
        lock_root = Path("/tmp")  # noqa: S108 -- per-user files are nofollow and owner-checked below
        paths = [lock_root / f"{prefix}-{project_key}.lock", lock_root / f"{prefix}-{context_key}.lock"]
        with ExitStack() as held:
            for path in paths:
                fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
                lock = held.enter_context(os.fdopen(fd, "a"))
                if os.fstat(lock.fileno()).st_uid != os.getuid():
                    raise RuntimeError("lab lock must be owned by the current user")
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError as exc:
                    raise RuntimeError("campaign already has a running parent for this lab") from exc
            out.parent.mkdir(parents=True, exist_ok=True)
            lock = held.enter_context((out.parent / f".{out.name}.campaign.lock").open("a"))
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("campaign already has a running parent for this output") from exc
            return func(*args, **kwargs)

    return wrapped


@_campaign_locked
def run_campaign(
    fault_ids: list[str],
    *,
    reps: int,
    seed: int,
    out_dir: Path,
    budget_usd: float = 10,
    max_llm_calls: int = 30,
    deadline_s: float = 120,
    resume: bool = False,
    hold_s: float = 20,
    detect_timeout_s: float = 360,
    agent_factory: AgentFactory | None = None,
    parallel_conditions: int = 1,
    planned_specs: list[runner.IncidentSpec] | None = None,
    selection_metadata: dict[str, Any] | None = None,
    selection_files: dict[str, bytes] | None = None,
    acknowledge_402: str | None = None,
    conditions_override: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if acknowledge_402 is not None and not resume:
        raise ValueError("HTTP 402 acknowledgement requires --resume")
    if not fault_ids or len(set(fault_ids)) != len(fault_ids) or any(f not in BY_ID for f in fault_ids):
        raise ValueError("fault IDs must be nonempty, known and unique")
    if reps < 1 or max_llm_calls < 1 or not 60 <= deadline_s <= 180:
        raise ValueError("reps/calls must be positive and deadline must be 60-180 seconds")
    if not 1 <= parallel_conditions <= 6:
        raise ValueError("parallel_conditions must be between 1 and 6")
    if parallel_conditions > 1 and agent_factory is not None:
        raise ValueError("custom agent factories require serial conditions")
    if agent_factory is None:
        agent_factory = _safe_factory
    if (planned_specs is None) != (selection_metadata is None) or (planned_specs is None) != (
        selection_files is None
    ):
        raise ValueError("matched plans require both explicit specs and selection metadata")
    if planned_specs is not None:
        if resume:
            raise ValueError("matched campaigns cannot automatically resume or retry")
        assert selection_files is not None and selection_metadata is not None
        for filename, key in (
            ("source_manifest.json", "source_manifest_sha256"),
            ("source_campaign.json", "source_campaign_sha256"),
            ("source_scorecard.json", "source_scorecard_sha256"),
            ("selection.json", "selection_sha256"),
        ):
            if filename not in selection_files or hashlib.sha256(
                selection_files[filename]
            ).hexdigest() != selection_metadata.get(key):
                raise ValueError(f"matched provenance file mismatch: {filename}")
        if ("provider_prices.json" in selection_files or "provider_prices_sha256" in selection_metadata) and (
            "provider_prices.json" not in selection_files
            or hashlib.sha256(selection_files["provider_prices.json"]).hexdigest()
            != selection_metadata.get("provider_prices_sha256")
        ):
            raise ValueError("matched provenance file mismatch: provider_prices.json")
        if (
            not planned_specs
            or len({s.index for s in planned_specs}) != len(planned_specs)
            or len({(s.fault_id, s.seed) for s in planned_specs}) != len(planned_specs)
            or any(s.index < 0 or s.fault_id not in fault_ids for s in planned_specs)
        ):
            raise ValueError("invalid or duplicated matched incident specifications")
    specs = planned_specs if planned_specs is not None else runner.plan(fault_ids, reps, seed)
    conditions = _condition_configs(max_llm_calls, deadline_s, parallel_conditions, conditions_override)
    args = {
        "faults": fault_ids,
        "reps": reps,
        "seed": seed,
        "budget_usd": budget_usd,
        "max_llm_calls": max_llm_calls,
        "deadline_s": deadline_s,
        "hold_s": hold_s,
        "detect_timeout_s": detect_timeout_s,
        "parallel_conditions": parallel_conditions,
    }
    if selection_metadata is not None:
        args["matched_selection"] = selection_metadata
    if parallel_conditions > 1:
        args["worker_watchdog_grace_s"] = WORKER_WATCHDOG_GRACE_S
    if resume:
        saved = json.loads((out_dir / "campaign.json").read_text())
        if saved["args"] != args or saved["conditions"] != conditions:
            raise ValueError("resume configuration differs from original campaign")
    else:
        out_dir.mkdir(parents=True, exist_ok=False)
        if selection_files is not None:
            provenance = out_dir / "provenance"
            provenance.mkdir()
            for filename in (
                "source_manifest.json",
                "source_campaign.json",
                "source_scorecard.json",
                "selection.json",
            ):
                with (provenance / filename).open("xb") as f:
                    f.write(selection_files[filename])
            if "provider_prices.json" in selection_files:
                with (provenance / "provider_prices.json").open("xb") as f:
                    f.write(selection_files["provider_prices.json"])
        (out_dir / "campaign.json").write_text(
            json.dumps(
                {
                    "args": args,
                    "conditions": conditions,
                    "exclusions": EXCLUSIONS,
                    "comparison_limitations": "Conditions observe the same ongoing fault; "
                    "live observations and control-plane overhead vary with time and concurrent workers. "
                    "Order is rotated, and comparisons are paired by physical incident.",
                },
                indent=2,
            )
        )
        runner.manifest(out_dir, specs, args)
        for condition in conditions:
            path = out_dir / "conditions" / condition["id"]
            path.mkdir(parents=True)
            runner.manifest(path, specs, {**args, "agent": condition})
    physics = out_dir / "physics"
    physics.mkdir(exist_ok=True)
    ledger = BudgetLedger(out_dir / "budget.sqlite", budget_usd)
    try:
        if acknowledge_402 is not None:
            ledger.acknowledge_402(acknowledge_402)
        elif ledger.stop_reason():
            raise RuntimeError("provider HTTP 402; resume requires explicit acknowledgement")
    except BaseException:
        ledger.close()
        raise
    broken = 0
    abort_reason: str | None = None
    try:
        for spec in specs:
            if ledger.stopped(min(float(c["max_request_cost_usd"]) for c in conditions)):
                abort_reason = ledger.stop_reason() or "budget exhausted or provider circuit open"
                break
            if all(not ledger.provider_available(c["providers"]) for c in conditions):
                abort_reason = "all configured provider circuits open"
                break
            name = f"{spec.index:03d}-{spec.fault_id}"
            physical = physics / "incidents" / name
            # Any partial physical attempt is never reinjected on resume.
            if physical.exists():
                continue
            ordered = conditions[:]
            random.Random(seed).shuffle(ordered)
            shift = spec.index % len(ordered)
            ordered = ordered[shift:] + ordered[:shift]
            summaries: dict[str, dict[str, Any]] = {}

            def paired(alerts: list[dict[str, Any]], _out: Path, incident_id: str) -> dict[str, Any]:
                nonlocal abort_reason
                if parallel_conditions > 1:
                    for offset in range(0, len(ordered), parallel_conditions):  # noqa: B023
                        if ledger.stop_reason():
                            abort_reason = ledger.stop_reason()
                            break
                        wave_results, cancelled = _parallel_wave(
                            ordered[offset : offset + parallel_conditions],  # noqa: B023
                            alerts,
                            incident_id,
                            out_dir,
                            name,  # noqa: B023
                            out_dir / "budget.sqlite",
                            budget_usd,
                        )
                        for summary in wave_results.values():
                            summary["campaign_concurrency"] = {
                                "limit": parallel_conditions,
                                "wave": offset // parallel_conditions,
                            }
                        summaries.update(wave_results)  # noqa: B023
                        if ledger.stop_reason():
                            abort_reason = ledger.stop_reason()
                            break
                        if cancelled:
                            abort_reason = "cancelled"
                            break
                    return {"status": "paired", "condition_order": [c["id"] for c in ordered]}  # noqa: B023
                for condition in ordered:  # noqa: B023
                    if ledger.stop_reason():
                        abort_reason = ledger.stop_reason()
                        break
                    path = out_dir / "conditions" / condition["id"] / "incidents" / name / "agent"  # noqa: B023
                    path.mkdir(parents=True, exist_ok=True)
                    print(f"  condition {condition['id']} started", flush=True)
                    if not ledger.provider_available(condition["providers"]):
                        summaries[condition["id"]] = {  # noqa: B023
                            "status": "unavailable",
                            "invocation_observed": False,
                            "error": "provider circuit open; no model request made",
                        }
                        print(f"  condition {condition['id']}: unavailable (no request)", flush=True)
                        continue
                    started = time.time()
                    try:
                        summaries[condition["id"]] = agent_factory(condition, ledger)(  # noqa: B023
                            alerts, path, incident_id + "-" + condition["id"]
                        )
                    except Exception as exc:  # noqa: BLE001
                        # Each failed condition stays in the denominator.
                        summaries[condition["id"]] = {  # noqa: B023
                            "status": "crashed",
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    summaries[condition["id"]]["campaign_timing"] = {  # noqa: B023
                        "started_at": started,
                        "finished_at": time.time(),
                    }
                    summaries[condition["id"]]["campaign_concurrency"] = {"limit": 1}  # noqa: B023
                    print(
                        f"  condition {condition['id']}: {summaries[condition['id']]['status']}",  # noqa: B023
                        flush=True,
                    )
                    if summaries[condition["id"]].get("status") == "cancelled":  # noqa: B023
                        abort_reason = "cancelled"
                        break
                    if ledger.stop_reason():
                        abort_reason = ledger.stop_reason()
                        break
                return {"status": "paired", "condition_order": [c["id"] for c in ordered]}  # noqa: B023

            previous_sigterm = signal.getsignal(signal.SIGTERM)

            def cancel_on_term(_signum: int, _frame: Any) -> None:
                raise KeyboardInterrupt

            signal.signal(signal.SIGTERM, cancel_on_term)
            try:
                result = runner.run_incident(
                    spec, physics, hold_s=hold_s, detect_timeout_s=detect_timeout_s, agent=paired
                )
                result_row = asdict(result)
            except KeyboardInterrupt:
                abort_reason = "cancelled"
                result_path = physical / "result.json"
                result_row = (
                    json.loads(result_path.read_text()) if result_path.exists() else {"status": "error"}
                )
            finally:
                signal.signal(signal.SIGTERM, previous_sigterm)

            for condition in conditions:
                dest = out_dir / "conditions" / condition["id"] / "incidents" / name
                dest.mkdir(parents=True, exist_ok=True)
                for filename in ("spec.json", "ground_truth.json", "alerts.json", "snapshot.json"):
                    source = physical / filename
                    if source.exists():
                        shutil.copy2(source, dest / filename)
                row = {**result_row, "agent": summaries.get(condition["id"], {"status": "not_started"})}
                (dest / "result.json").write_text(json.dumps(row, indent=2))
                with (out_dir / "conditions" / condition["id"] / "results.jsonl").open("a") as f:
                    f.write(json.dumps({"index": spec.index, "fault_id": spec.fault_id, **row}) + "\n")
            if abort_reason:
                break
            broken = (
                broken + 1 if result_row.get("status") == "error" or result_row.get("revert_error") else 0
            )
            if broken >= 2:
                abort_reason = "two consecutive infrastructure errors"
                break
    finally:
        ledger.close()
        from .scoring import score_runs

        card = score_runs([out_dir / "conditions" / c["id"] for c in conditions])
        card["abort_reason"] = abort_reason
        (out_dir / "scorecard.json").write_text(json.dumps(card, indent=2))
    return card
