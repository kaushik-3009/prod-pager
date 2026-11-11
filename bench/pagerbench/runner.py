"""Benchmark runner: reset → load → health gate → noise + inject → wait for page → hold → collect → revert.

With an `agent` callable (M3+), the agent investigates right after the page,
while the fault is still live, and before the hold/collect/revert phases. It is
given only the firing alerts; ground truth stays in the run directory, which no
agent tool can read (DESIGN I3).
"""

from __future__ import annotations

import json
import platform
import random
import subprocess
import time
import traceback
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from . import noise, sh, stack
from .faults.base import Ctx, Fault
from .faults.catalog import BY_ID

# (alerts, out_dir, incident_id) -> summary dict written into the result
AgentFn = Callable[[list[dict[str, Any]], Path, str], dict[str, Any]]


@dataclass(frozen=True)
class IncidentSpec:
    index: int
    fault_id: str
    seed: int
    load: stack.LoadProfile
    inject_offset_s: float  # after the health gate passes
    noise: tuple[noise.Noise, ...]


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
    agent: dict[str, Any] | None = None  # status, usage, root_cause, ttd_s (M3+)


def plan(fault_ids: list[str], reps: int, seed: int) -> list[IncidentSpec]:
    """Deterministic, shuffled incident plan (unit-tested)."""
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
                inject_offset_s=round(r.uniform(20, 90), 1),
                noise=tuple(noise.sample(r, exclude_service=BY_ID[fid].truth.service)),
            )
        )
    return specs


def _first_new_critical(skip: int) -> dict[str, Any] | None:
    """First critical firing notification received after the first `skip` ones."""
    for a in stack.sink_alerts()[skip:]:
        if a.get("status") == "firing" and a["labels"].get("severity") == "critical":
            return a
    return None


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


def run_incident(
    spec: IncidentSpec,
    out_dir: Path,
    *,
    hold_s: float,
    detect_timeout_s: float,
    log: Any = print,
    agent: AgentFn | None = None,
) -> IncidentResult:
    fault: Fault = BY_ID[spec.fault_id]
    d = out_dir / "incidents" / f"{spec.index:03d}-{spec.fault_id}"
    d.mkdir(parents=True, exist_ok=False)
    (d / "spec.json").write_text(json.dumps(asdict(spec), indent=2, default=str))
    (d / "ground_truth.json").write_text(json.dumps(fault.truth.to_json(), indent=2))
    res = IncidentResult()
    ctx = Ctx(rng_seed=spec.seed)
    load: stack.Load | None = None
    injected = False
    try:
        stack.reset(log=lambda m: log(f"  {m}"))
        load = stack.Load(spec.load, d / "k6.log")
        time.sleep(20)  # warm-up: pools, caches, rate windows
        if not load.alive():
            raise RuntimeError(f"load generator exited during warm-up; inspect {d / 'k6.log'}")
        gate = stack.health_gate()
        res.gate_waited_s, res.gate_reason = round(gate.waited_s, 1), gate.reason
        if not gate.ok:
            res.status = "invalid"
            log(f"  health gate failed: {gate.reason}")
            return res

        if not load.alive():
            raise RuntimeError(f"load generator exited before injection; inspect {d / 'k6.log'}")

        t_inject = time.time() + spec.inject_offset_s
        pending = sorted(spec.noise, key=lambda n: n.offset_s)

        def run_due_noise(now: float) -> None:
            while pending and now >= t_inject + pending[0].offset_s:
                n = pending.pop(0)
                tag = f"{n.kind}:{n.service}@{now - t_inject:+.0f}s"
                try:
                    n.apply()
                except Exception as e:  # noqa: BLE001
                    # Noise is best-effort decoration. In detect-n4 a decoy deploy
                    # during db-connection-hog could not open a connection for its
                    # ledger row ("too many clients"), which killed the incident.
                    tag += f"!failed:{type(e).__name__}"
                    log(f"  noise {tag}")
                res.noise_applied.append(tag)

        while time.time() < t_inject:
            run_due_noise(time.time())
            time.sleep(min(1.0, max(0.0, t_inject - time.time())))
        before = stack.sink_alerts()
        res.pre_inject_alerts = sorted({_alert_key(a) for a in before if a.get("status") == "firing"})
        fault.inject(ctx)
        injected = True
        res.injected_at = time.time()
        res.fault_params = dict(ctx.params)
        log(f"  injected {fault.id}")

        deadline = res.injected_at + detect_timeout_s
        while time.time() < deadline:
            if not load.alive():
                raise RuntimeError(f"load generator exited during detection; inspect {d / 'k6.log'}")
            run_due_noise(time.time())
            a = _first_new_critical(len(before))
            if a:
                res.detected_at = time.time()
                res.detection_latency_s = round(res.detected_at - res.injected_at, 1)
                res.first_alert = _alert_key(a)
                res.first_alert_expected = _family(a["labels"]["alertname"]) in {
                    _family(x) for x in fault.expected_alerts
                }
                res.status = "detected"
                log(f"  detected in {res.detection_latency_s}s via {res.first_alert}")
                break
            time.sleep(2)
        else:
            res.status = "undetected"
            log(f"  NOT detected within {detect_timeout_s:.0f}s")
        if res.status == "detected" and agent is not None:
            firing = [a for a in stack.sink_alerts()[len(before) :] if a.get("status") == "firing"]
            log(f"  agent investigating {len(firing)} alert(s)")
            try:
                res.agent = agent(firing, d / "agent", f"{out_dir.name}-{spec.index:03d}")
            except Exception as e:  # noqa: BLE001 - an agent crash is a scored outcome, not a runner error
                res.agent = {"status": "crashed", "error": f"{type(e).__name__}: {e}"}
                (d / "agent_error.txt").write_text(traceback.format_exc())
            log(f"  agent: {res.agent.get('status')} root_cause={res.agent.get('root_cause')}")
        if res.status == "detected":
            hold_end = time.time() + hold_s
            while time.time() < hold_end:
                run_due_noise(time.time())
                time.sleep(1)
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
        (d / "result.json").write_text(json.dumps(asdict(res), indent=2))


def manifest(out_dir: Path, specs: list[IncidentSpec], args: dict[str, Any]) -> None:
    sha = sh.run(["git", "-C", str(sh.ROOT), "rev-parse", "HEAD"]).strip()
    dirty = bool(sh.run(["git", "-C", str(sh.ROOT), "status", "--porcelain"]).strip())
    (out_dir / "manifest.json").write_text(
        json.dumps(
            {
                "git_sha": sha,
                "git_dirty": dirty,
                "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "host": {
                    "machine": platform.machine(),
                    "system": platform.platform(),
                    "cpu": subprocess.run(
                        ["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True
                    ).stdout.strip(),
                },
                "args": args,
                "incidents": [asdict(s) for s in specs],
            },
            indent=2,
            default=str,
        )
    )


def run(
    fault_ids: list[str],
    *,
    reps: int,
    seed: int,
    out_dir: Path,
    hold_s: float,
    detect_timeout_s: float,
    agent: AgentFn | None = None,
    agent_config: dict[str, Any] | None = None,
) -> list[tuple[IncidentSpec, IncidentResult]]:
    specs = plan(fault_ids, reps, seed)
    out_dir.mkdir(parents=True, exist_ok=False)
    manifest(
        out_dir,
        specs,
        {
            "reps": reps,
            "seed": seed,
            "hold_s": hold_s,
            "detect_timeout_s": detect_timeout_s,
            "agent": agent_config,
        },
    )
    results = []
    broken = 0  # consecutive incidents that errored or failed to revert
    for s in specs:
        print(
            f"[{s.index + 1}/{len(specs)}] {s.fault_id} load={s.load.name} offset={s.inject_offset_s}s "
            f"noise={[n.kind + ':' + n.service for n in s.noise]}",
            flush=True,
        )
        r = run_incident(s, out_dir, hold_s=hold_s, detect_timeout_s=detect_timeout_s, agent=agent)
        results.append((s, r))
        with (out_dir / "results.jsonl").open("a") as f:
            f.write(json.dumps({"index": s.index, "fault_id": s.fault_id, **asdict(r)}) + "\n")
        broken = broken + 1 if (r.status == "error" or r.revert_error) else 0
        if broken >= 2:
            # The stack is probably stuck (sweep1: an unrevertable fault turned the
            # next five incidents into errors). Stop rather than record noise.
            last = r.error or r.revert_error
            print(f"ABORT: {broken} consecutive broken incidents; last: {last}", flush=True)
            break
    return results
