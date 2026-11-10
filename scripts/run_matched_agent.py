"""Run selected recorded incident specifications against one pinned provider.

The optional appended fault is a separately labeled contingency, not a replacement
for a failed recorded incident. No failed incident is silently retried.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, replace
from pathlib import Path

from pagerbench import noise, runner, stack
from pagerbench.__main__ import _claude_agent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--only", required=True, help="comma-separated fault ids, including any --append-fault")
    ap.add_argument("--append-fault", default=None)
    ap.add_argument("--seed", type=int, default=41)
    ap.add_argument("--provider", choices=("morph", "darkbloom"), required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.out.exists():
        ap.error("output exists; preserve each attempt in its own directory")
    raw = a.manifest.read_bytes()
    original = json.loads(raw)
    wanted = set(a.only.split(","))
    specs = [
        runner.IncidentSpec(
            **{
                **s,
                "load": stack.LoadProfile(**s["load"]),
                "noise": tuple(noise.Noise(**n) for n in s["noise"]),
            }
        )
        for s in original["incidents"]
        if s["fault_id"] in wanted
    ]
    if a.append_fault:
        specs.append(replace(runner.plan([a.append_fault], 1, a.seed)[0], index=len(original["incidents"])))
    if not specs or {s.fault_id for s in specs} != wanted:
        ap.error("selected fault ids must match recorded specifications plus the appended fault")
    cfg = {
        "backend": "openrouter",
        "model": None,
        "effort": "medium",
        "providers": a.provider,
        "max_llm_calls": 30,
        "runbooks": True,
    }
    agent = _claude_agent(cfg)
    a.out.mkdir(parents=True)
    runner.manifest(
        a.out,
        specs,
        {
            "source_manifest_sha256": hashlib.sha256(raw).hexdigest(),
            "append_fault": a.append_fault,
            "append_seed": a.seed,
            "hold_s": 20,
            "detect_timeout_s": 360,
            "agent": cfg,
            "http_retry_policy": {
                "max_attempts": 3,
                "timeout_s": 180,
                "backoff_s": 2,
                "backoff": "exponential",
            },
        },
    )
    failed = False
    broken = 0
    for s in specs:
        print(f"{s.fault_id}: recorded load={s.load.name}, seed={s.seed}, provider={a.provider}", flush=True)
        result = runner.run_incident(s, a.out, hold_s=20, detect_timeout_s=360, agent=agent)
        with (a.out / "results.jsonl").open("a") as f:
            f.write(json.dumps({"index": s.index, "fault_id": s.fault_id, **asdict(result)}) + "\n")
        failed |= (
            result.status != "detected"
            or bool(result.revert_error)
            or not result.agent
            or result.agent.get("status") != "complete"
        )
        broken = broken + 1 if result.status == "error" or result.revert_error else 0
        if broken >= 2:
            print("Stopped after two infrastructure errors; remaining incidents are unrun.", flush=True)
            break
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
