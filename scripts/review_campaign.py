"""Serial, budget-reserved Liquid shadow reviews over a preselected list of reports."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import math
import os
import sqlite3
from pathlib import Path
from typing import Any

from pageragent import decision

CAP_USD = 0.25


def journal_charge(path: Path) -> float:
    with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as db:
        row = db.execute("SELECT state,reserved_usd,cost_usd FROM request").fetchone()
    if row is None:
        raise ValueError("missing request journal row")
    reserve, cost = row[1], row[2]
    if (
        isinstance(reserve, bool)
        or not isinstance(reserve, (int, float))
        or not math.isfinite(reserve)
        or reserve <= 0
    ):
        raise ValueError("invalid request reservation")
    if cost is None:
        return float(reserve)
    if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not math.isfinite(cost) or cost < 0:
        raise ValueError("invalid recorded cost")
    return float(cost)


def batch_charge(path: Path) -> float:
    with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as db:
        rows = db.execute("SELECT reserved,cost FROM reviews").fetchall()
    total = 0.0
    for reserve, cost in rows:
        charge = reserve if cost is None else cost
        if (
            isinstance(charge, bool)
            or not isinstance(charge, (int, float))
            or not math.isfinite(charge)
            or charge < 0
        ):
            raise ValueError("invalid prior batch charge")
        total += float(charge)
    return total


def campaign(
    selection: Path,
    out: Path,
    prior: list[Path],
    *,
    resume: bool,
    live: bool,
    prior_batches: list[Path] | None = None,
) -> dict[str, Any]:
    raw = selection.read_bytes()
    entries = json.loads(raw)
    if (
        not isinstance(entries, list)
        or not entries
        or len(entries) > 20
        or any(not isinstance(item, str) for item in entries)
    ):
        raise ValueError("selection must be a JSON array of one to twenty agent directory paths")
    paths = [str(Path(item).resolve()) for item in entries]
    if len(paths) != len(set(paths)):
        raise ValueError("duplicate investigation directory")
    prior_paths = [str(path.resolve()) for path in prior]
    if len(prior_paths) != len(set(prior_paths)):
        raise ValueError("duplicate prior request journal")
    batch_paths = [str(path.resolve()) for path in (prior_batches or [])]
    if len(batch_paths) != len(set(batch_paths)) or set(batch_paths) & set(prior_paths):
        raise ValueError("duplicate prior batch or journal")
    charges = [journal_charge(Path(path)) for path in prior_paths] + [
        batch_charge(Path(path)) for path in batch_paths
    ]
    settings = {
        "selection_sha256": hashlib.sha256(raw).hexdigest(),
        "paths": paths,
        "prior": prior_paths,
        "prior_batches": batch_paths,
        "prior_charges": charges,
        "cap_usd": CAP_USD,
        "live": live,
    }
    if not live:
        return {
            "mode": "plan",
            "cap_usd": CAP_USD,
            "selected": len(paths),
            "missing_reports": sum(not (Path(path) / "report.json").is_file() for path in paths),
            "prior_charge_usd": sum(charges),
        }
    out = out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    with (out.parent / f".{out.name}.review.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if resume:
            if json.loads((out / "selection.json").read_text()) != settings:
                raise ValueError("selection, prior charges or run settings differ from original batch")
        else:
            out.mkdir(mode=0o700, exist_ok=False)
            (out / "selection.json").write_text(json.dumps(settings, indent=2))
        db = sqlite3.connect(out / "batch.sqlite")
        try:
            db.execute(
                "CREATE TABLE IF NOT EXISTS reviews (idx INTEGER PRIMARY KEY, source TEXT NOT NULL, "
                "state TEXT NOT NULL, reserved REAL NOT NULL, cost REAL, error TEXT)"
            )
            db.commit()
            for index, source in enumerate(paths):
                existing = db.execute("SELECT state FROM reviews WHERE idx=?", (index,)).fetchone()
                if existing:
                    continue  # never automatically retry an interrupted or failed attempt
                if not (Path(source) / "report.json").is_file():
                    db.execute(
                        "INSERT INTO reviews VALUES (?, ?, 'missing_report', 0, 0, NULL)", (index, source)
                    )
                    db.commit()
                    continue
                # Validate before reserving and before network access.
                try:
                    decision.prepare(Path(source))
                except Exception as exc:  # noqa: BLE001 - record malformed source without its contents
                    db.execute(
                        "INSERT INTO reviews VALUES (?, ?, 'invalid_source', 0, 0, ?)",
                        (index, source, type(exc).__name__),
                    )
                    db.commit()
                    continue
                total = sum(charges) + float(
                    db.execute(
                        "SELECT COALESCE(SUM(CASE WHEN cost IS NULL THEN reserved ELSE cost END),0) "
                        "FROM reviews"
                    ).fetchone()[0]
                )
                if total + decision.RESERVATION_USD > CAP_USD + 1e-12:
                    break
                db.execute(
                    "INSERT INTO reviews VALUES (?, ?, 'reserved', ?, NULL, NULL)",
                    (index, source, decision.RESERVATION_USD),
                )
                db.commit()
                output = out / f"{index:03d}"
                error = None
                try:
                    decision.run(Path(source), output, live=True, max_cost_usd=decision.RESERVATION_USD)
                    state = "complete"
                except Exception as exc:  # noqa: BLE001 - stop after any uncertain/error response
                    state, error = "failed", type(exc).__name__
                request = output / "request.sqlite"
                cost = None
                if request.is_file():
                    with sqlite3.connect(f"file:{request.resolve()}?mode=ro", uri=True) as individual:
                        row = individual.execute("SELECT cost_usd FROM request").fetchone()
                    if row and row[0] is not None:
                        cost = journal_charge(request)
                db.execute(
                    "UPDATE reviews SET state=?,cost=?,error=? WHERE idx=?", (state, cost, error, index)
                )
                db.commit()
                if error:
                    break
            rows = [
                dict(zip(("index", "source", "state", "reserved_usd", "cost_usd", "error"), row, strict=True))
                for row in db.execute("SELECT idx,source,state,reserved,cost,error FROM reviews ORDER BY idx")
            ]
            total = sum(charges) + sum(
                row["cost_usd"] if row["cost_usd"] is not None else row["reserved_usd"] for row in rows
            )
            result = {
                "cap_usd": CAP_USD,
                "charged_or_reserved_usd": total,
                "prior_charges": charges,
                "reviews": rows,
                "no_automatic_retries": True,
            }
            temporary = out / "manifest.tmp"
            temporary.write_text(json.dumps(result, indent=2))
            os.replace(temporary, out / "manifest.json")
            return result
        finally:
            db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--selection", required=True, type=Path, help="JSON array of investigator directories"
    )
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--prior", action="append", type=Path, default=[], help="prior request.sqlite to count"
    )
    parser.add_argument(
        "--prior-batch",
        action="append",
        type=Path,
        default=[],
        help="prior batch.sqlite; counts its review charges and reservations",
    )
    parser.add_argument("--live", action="store_true", help="perform serial billable requests")
    parser.add_argument("--resume", action="store_true", help="continue without retrying prior attempts")
    args = parser.parse_args()
    print(
        json.dumps(
            campaign(
                args.selection,
                args.out,
                args.prior,
                resume=args.resume,
                live=args.live,
                prior_batches=args.prior_batch,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
