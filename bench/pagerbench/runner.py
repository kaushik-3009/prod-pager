"""Benchmark runner: one incident is reset → load → health gate → inject → page →
investigate (every agent condition, serially, against the same live fault) →
hold → collect → revert.

Agents receive only the firing alerts. Ground truth is written into the incident
directory after every condition has finished (DESIGN I3), so even an agent with
file access could not read it during the investigation.
"""

from __future__ import annotations

import json
import platform
import random
import subprocess
import time
import traceback
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from . import noise, sh, stack
from .faults.base import Ctx, Fault
from .faults.catalog import BY_ID

WARMUP_S = 20  # pools, caches and 30 s rate windows settle before the health gate
INJECT_OFFSET_S = (20.0, 90.0)  # random delay after the gate, so injection time is not a cue
DETECT_POLL_S = 2
TICK_S = 1.0  # noise/hold loop granularity
MAX_CONSECUTIVE_BROKEN = 2  # errored or unrevertable incidents in a row: the lab is stuck, stop

# (alerts, out_dir, incident_id) -> summary dict recorded in result.json
AgentFn = Callable[[list[dict[str, Any]], Path, str], dict[str, Any]]
Log = Callable[[str], None]


@dataclass(frozen=True)
class Condition:
    """One agent configuration; `config["id"]` names its directory and scorecard group."""

    config: dict[str, Any]
    agent: AgentFn

    @property
    def id(self) -> str:
        return str(self.config["id"])


@dataclass(frozen=True)
class IncidentSpec:
    index: int
    fault_id: str
    seed: int
    load: stack.LoadProfile
    inject_offset_s: float  # after the health gate passes
    noise: tuple[noise.Noise, ...]

    @property
    def name(self) -> str:
        return f"{self.index:03d}-{self.fault_id}"


@dataclass
class IncidentResult:
    status: str = "error"  # detected | undetected | invalid | error
    gate_waited_s: float | None = None
    gate_reason: str = ""
    injected_at: float | None = None  # unix seconds
    detected_at: float | None = None
    detection_latency_s: float | None = None
    first_alert: str | None = None
    first_alert_expected: bool | None = None
    alerts_fired: list[str] = field(default_factory=list)
    pre_inject_alerts: list[str] = field(default_factory=list)  # contamination check
    noise_applied: list[str] = field(default_factory=list)
    revert_error: str | None = None
    error: str | None = None
    fault_params: dict[str, Any] = field(default_factory=dict)
    # Observability backends that restarted between the gate and the end of the
    # investigations; evidence may be missing for those incidents (E24).
    backend_restarts: dict[str, int] = field(default_factory=dict)
    conditions: dict[str, dict[str, Any]] = field(default_factory=dict)  # condition id -> agent summary


@dataclass
class SpendLedger:
    """Sum of measured investigation cost, plus any reason the run must stop (`halt`).

    An unknown cost under a cap stops the run, as does a condition whose worst-case
    cost no longer fits under the cap.
    """

    cap_usd: float | None = None
    spent_usd: float = 0.0
    unknown_cost: int = 0
    halt: str | None = None  # out of credits, or cancelled by the operator

    def add(self, cost_usd: float | None) -> None:
        if cost_usd is None:
            self.unknown_cost += 1
        else:
            self.spent_usd += cost_usd

    def exhausted(self, reserve_usd: float = 0.0) -> str | None:
        """Why the next investigation, which may cost up to `reserve_usd`, must not run."""
        if self.halt:
            return self.halt
        if self.cap_usd is None:
            return None
        if self.unknown_cost:
            return f"spend cap set but {self.unknown_cost} investigation(s) had unknown cost"
        if self.spent_usd >= self.cap_usd or self.spent_usd + reserve_usd > self.cap_usd:
            return (
                f"spend cap: ${self.spent_usd:.4f} spent + ${reserve_usd:.4f} reserved "
                f"exceeds ${self.cap_usd:.4f}"
                if reserve_usd
                else f"spend cap reached: ${self.spent_usd:.4f} of ${self.cap_usd:.4f}"
            )
        return None


def halt_reason(out: Path, summary: dict[str, Any]) -> str | None:
    """A condition outcome that must stop the whole run: cancelled, or out of credits."""
    try:
        run = json.loads((out / "run.json").read_text())
    except (OSError, ValueError):
        run = {}
    run = run if isinstance(run, dict) else {}
    if "cancelled" in (summary.get("status"), run.get("status")):
        return "cancelled"
    error = run.get("error")
    if isinstance(error, dict) and error.get("status_code") == 402:
        return "out of credits (HTTP 402)"
    return None


def _reserve(c: Condition) -> float:
    cost = c.config.get("max_cost_usd")
    return float(cost) if isinstance(cost, int | float) else 0.0


def investigation_cost(out: Path) -> float | None:
    """Measured USD for one investigation directory; None when any request's cost is unknown."""
    try:
        cost = json.loads((out / "run.json").read_text())["usage"]["cost_usd"]
        if isinstance(cost, int | float) and not isinstance(cost, bool):
            return float(cost)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        events = [json.loads(line) for line in (out / "transcript.jsonl").read_text().splitlines() if line]
    except OSError:
        return 0.0  # nothing was recorded, so nothing was requested
    except ValueError:
        return None
    attempts = sum(e.get("kind") == "request_attempt" for e in events)
    llm = [e for e in events if e.get("kind") == "llm"]
    costs = [(e.get("usage") or {}).get("cost_usd") for e in llm]
    known = [float(c) for c in costs if isinstance(c, int | float) and not isinstance(c, bool)]
    if len(known) != len(llm) or attempts > len(llm):
        return None
    return sum(known)


def plan(fault_ids: list[str], reps: int, seed: int) -> list[IncidentSpec]:
    """Deterministic, shuffled incident plan."""
    rng = random.Random(seed)
    pairs = [(fid, r) for fid in fault_ids for r in range(reps)]
    rng.shuffle(pairs)
    specs = []
    for i, (fid, _) in enumerate(pairs):
        s = rng.randrange(2**31)
        r = random.Random(s)
        specs.append(
            IncidentSpec(
                index=i,
                fault_id=fid,
                seed=s,
                load=stack.LoadProfile.sample(r),
                inject_offset_s=round(r.uniform(*INJECT_OFFSET_S), 1),
                noise=tuple(noise.sample(r, exclude_service=BY_ID[fid].truth.service)),
            )
        )
    return specs


def _family(alertname: str) -> str:
    """Fast and slow burn-rate pages are one alert family."""
    return alertname.removesuffix("Fast").removesuffix("Slow")


def _alert_key(a: dict[str, Any]) -> str:
    return f"{a['labels']['alertname']}/{a['labels'].get('service', '')}"


SNAPSHOT_QUERIES = {
    "error_ratio_30s": "service:http_error_ratio:rate30s",
    "slow_ratio_30s": "service:http_slow_ratio:rate30s",
    "rps_30s": "service:http_requests:rate30s",
    "db_pool_in_use": "db_pool_acquired_conns / db_pool_max_conns",
    "queue_lag": "queue_consumer_lag + queue_pending_messages",
    "up": 'up{job="sut"}',
    "rss_mb": 'process_resident_memory_bytes{job="sut"} / 1e6',
}


def snapshot() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, q in SNAPSHOT_QUERIES.items():
        try:
            out[k] = {
                r["metric"].get("service", r["metric"].get("instance", "?")): round(float(r["value"][1]), 4)
                for r in stack.prom_query(q)
            }
        except (sh.CommandError, OSError, KeyError, ValueError) as e:
            out[k] = f"error: {e}"
    return out


class NoiseSchedule:
    """Red herrings applied at their offsets relative to injection; failures are recorded, not raised."""

    def __init__(self, items: tuple[noise.Noise, ...], t_inject: float, res: IncidentResult, log: Log):
        self.pending = sorted(items, key=lambda n: n.offset_s)
        self.t_inject, self.res, self.log = t_inject, res, log

    def tick(self) -> None:
        now = time.time()
        while self.pending and now >= self.t_inject + self.pending[0].offset_s:
            n = self.pending.pop(0)
            tag = f"{n.kind}:{n.service}@{now - self.t_inject:+.0f}s"
            try:
                n.apply()
            except Exception as e:  # noqa: BLE001 - noise is decoration; it must not kill the incident
                tag += f"!failed:{type(e).__name__}"
                self.log(f"  noise {tag}")
            self.res.noise_applied.append(tag)

    def sleep_until(self, t: float, step: float) -> None:
        while time.time() < t:
            self.tick()
            time.sleep(min(step, max(0.0, t - time.time())))


def _start_load(spec: IncidentSpec, d: Path, log: Log) -> stack.Load:
    stack.reset(log=lambda m: log(f"  {m}"))
    load = stack.Load(spec.load, d / "k6.log")
    time.sleep(WARMUP_S)
    return load


def _check_load(load: stack.Load, phase: str, d: Path) -> None:
    if not load.alive():
        raise RuntimeError(f"load generator exited {phase}; inspect {d / 'k6.log'}")


def _gate(res: IncidentResult, log: Log) -> bool:
    gate = stack.health_gate()
    res.gate_waited_s, res.gate_reason = round(gate.waited_s, 1), gate.reason
    if not gate.ok:
        res.status = "invalid"
        log(f"  health gate failed: {gate.reason}")
    return gate.ok


def _detect(
    fault: Fault,
    res: IncidentResult,
    load: stack.Load,
    sched: NoiseSchedule,
    skip: int,
    timeout_s: float,
    d: Path,
) -> None:
    """Poll the alert sink for the first new critical page."""
    assert res.injected_at is not None
    deadline = res.injected_at + timeout_s
    while time.time() < deadline:
        _check_load(load, "during detection", d)
        sched.tick()
        new = [a for a in stack.sink_alerts()[skip:] if a.get("status") == "firing"]
        page = next((a for a in new if a["labels"].get("severity") == "critical"), None)
        if page:
            res.detected_at = time.time()
            res.detection_latency_s = round(res.detected_at - res.injected_at, 1)
            res.first_alert = _alert_key(page)
            res.first_alert_expected = _family(page["labels"]["alertname"]) in {
                _family(x) for x in fault.expected_alerts
            }
            res.status = "detected"
            return
        time.sleep(DETECT_POLL_S)
    res.status = "undetected"


def investigate(
    d: Path,
    incident_id: str,
    alerts: list[dict[str, Any]],
    conditions: Sequence[Condition],
    ledger: SpendLedger,
    rotation: int,
    log: Log,
) -> dict[str, dict[str, Any]]:
    """Run every condition serially; each writes into d/conditions/<id>/. Every outcome is kept."""
    shift = rotation % len(conditions) if conditions else 0
    ordered = [*conditions[shift:], *conditions[:shift]]  # rotate so no condition always goes first
    out: dict[str, dict[str, Any]] = {}
    for c in ordered:
        path = d / "conditions" / c.id
        stop = ledger.exhausted(_reserve(c))
        if stop:
            out[c.id] = {"status": "unrun", "error": stop}
            log(f"  {c.id}: unrun ({stop})")
            continue
        path.mkdir(parents=True)
        started = time.time()
        try:
            summary = c.agent(alerts, path, f"{incident_id}-{c.id}")
        except Exception as e:  # noqa: BLE001 - a crash is a scored outcome, not a runner error
            summary = {"status": "crashed", "error": f"{type(e).__name__}: {e}"}
            (path / "error.txt").write_text(traceback.format_exc())
        summary["wall_s"] = round(time.time() - started, 1)
        summary["order"] = len(out)
        ledger.add(investigation_cost(path))
        ledger.halt = ledger.halt or halt_reason(path, summary)
        out[c.id] = summary
        log(f"  {c.id}: {summary.get('status')} root_cause={summary.get('root_cause')}")
    return out


def run_incident(
    spec: IncidentSpec,
    out_dir: Path,
    *,
    hold_s: float,
    detect_timeout_s: float,
    conditions: Sequence[Condition] = (),
    ledger: SpendLedger | None = None,
    log: Log = print,
) -> IncidentResult:
    fault: Fault = BY_ID[spec.fault_id]
    d = out_dir / "incidents" / spec.name
    d.mkdir(parents=True, exist_ok=False)
    (d / "spec.json").write_text(json.dumps(asdict(spec), indent=2, default=str))
    res = IncidentResult()
    ctx = Ctx(rng_seed=spec.seed)
    load: stack.Load | None = None
    injected = False
    try:
        load = _start_load(spec, d, log)
        _check_load(load, "during warm-up", d)
        if not _gate(res, log):
            return res
        restarts_at_gate = stack.backend_restarts()
        _check_load(load, "before injection", d)
        sched = NoiseSchedule(spec.noise, time.time() + spec.inject_offset_s, res, log)
        sched.sleep_until(sched.t_inject, TICK_S)
        before = stack.sink_alerts()
        res.pre_inject_alerts = sorted({_alert_key(a) for a in before if a.get("status") == "firing"})
        fault.inject(ctx)
        injected, res.injected_at, res.fault_params = True, time.time(), dict(ctx.params)
        log(f"  injected {fault.id}")
        _detect(fault, res, load, sched, len(before), detect_timeout_s, d)
        log(
            f"  {res.status}"
            + (f" in {res.detection_latency_s}s via {res.first_alert}" if res.first_alert else "")
        )
        if res.status == "detected" and conditions:
            firing = [a for a in stack.sink_alerts()[len(before) :] if a.get("status") == "firing"]
            log(f"  investigating {len(firing)} alert(s) with {len(conditions)} condition(s)")
            iid = f"{out_dir.name}-{spec.index:03d}"
            res.conditions = investigate(d, iid, firing, conditions, ledger or SpendLedger(), spec.index, log)
        after = stack.backend_restarts()
        res.backend_restarts = {
            s: after[s] - n for s, n in restarts_at_gate.items() if n >= 0 and after.get(s, -1) > n
        }
        if res.backend_restarts:
            log(f"  WARNING backend restarted during the incident: {res.backend_restarts}")
        if res.status == "detected":
            sched.sleep_until(time.time() + hold_s, TICK_S)
        alerts = stack.sink_alerts()
        res.alerts_fired = sorted({_alert_key(a) for a in alerts if a.get("status") == "firing"})
        (d / "alerts.json").write_text(json.dumps(alerts, indent=2))
        (d / "snapshot.json").write_text(json.dumps(snapshot(), indent=2))
        return res
    except Exception as e:  # noqa: BLE001 - record and continue the benchmark
        res.status, res.error = "error", f"{type(e).__name__}: {e}"
        (d / "error.txt").write_text(traceback.format_exc())
        log(f"  ERROR {res.error}")
        return res
    finally:
        if injected:
            try:
                fault.revert(ctx)
            except Exception as e:  # noqa: BLE001
                res.revert_error = f"{type(e).__name__}: {e}"
        if load:
            load.stop()
        # Written only now: every agent condition has finished (I3).
        (d / "ground_truth.json").write_text(json.dumps(fault.truth.to_json(), indent=2))
        (d / "result.json").write_text(json.dumps(asdict(res), indent=2))


def write_manifest(out_dir: Path, specs: list[IncidentSpec], args: dict[str, Any]) -> None:
    def cmd(*argv: str) -> str:
        return subprocess.run(argv, capture_output=True, text=True, check=False).stdout.strip()

    manifest = {
        "git_sha": cmd("git", "-C", str(sh.ROOT), "rev-parse", "HEAD"),
        "git_dirty": bool(cmd("git", "-C", str(sh.ROOT), "status", "--porcelain")),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "host": {
            "machine": platform.machine(),
            "system": platform.platform(),
            "cpu": cmd("sysctl", "-n", "machdep.cpu.brand_string"),
        },
        "args": args,
        "incidents": [asdict(s) for s in specs],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str))


def _append(path: Path, row: dict[str, Any]) -> None:
    with path.open("a") as f:
        f.write(json.dumps(row) + "\n")


def run(
    fault_ids: list[str],
    *,
    reps: int,
    seed: int,
    out_dir: Path,
    hold_s: float,
    detect_timeout_s: float,
    conditions: Sequence[Condition] = (),
    max_cost_usd: float | None = None,
    log: Log = print,
) -> list[IncidentResult]:
    """Run the plan serially. Stops on a spend cap, out of credits, cancellation or a stuck lab;
    the rest are recorded as unrun."""
    specs = plan(fault_ids, reps, seed)
    out_dir.mkdir(parents=True, exist_ok=False)
    args = {
        "faults": fault_ids,
        "reps": reps,
        "seed": seed,
        "hold_s": hold_s,
        "detect_timeout_s": detect_timeout_s,
        "max_cost_usd": max_cost_usd,
        "conditions": [c.config for c in conditions],
    }
    write_manifest(out_dir, specs, args)
    ledger = SpendLedger(max_cost_usd)
    results: list[IncidentResult] = []
    broken = 0
    stop: str | None = None
    cheapest = min((_reserve(c) for c in conditions), default=0.0)
    for s in specs:
        stop = stop or ledger.exhausted(cheapest)
        if stop:
            _append(
                out_dir / "results.jsonl",
                {"index": s.index, "fault_id": s.fault_id, "status": "unrun", "error": stop},
            )
            continue
        noise_desc = [n.kind + ":" + n.service for n in s.noise]
        log(
            f"[{s.index + 1}/{len(specs)}] {s.fault_id} load={s.load.name} "
            f"offset={s.inject_offset_s}s noise={noise_desc}"
        )
        r = run_incident(
            s,
            out_dir,
            hold_s=hold_s,
            detect_timeout_s=detect_timeout_s,
            conditions=conditions,
            ledger=ledger,
            log=log,
        )
        results.append(r)
        _append(out_dir / "results.jsonl", {"index": s.index, "fault_id": s.fault_id, **asdict(r)})
        (out_dir / "spend.json").write_text(json.dumps(asdict(ledger), indent=2))
        broken = broken + 1 if (r.status == "error" or r.revert_error) else 0
        if broken >= MAX_CONSECUTIVE_BROKEN:
            stop = f"{broken} consecutive broken incidents; last: {r.error or r.revert_error}"
            log(f"ABORT: {stop}")
    return results
