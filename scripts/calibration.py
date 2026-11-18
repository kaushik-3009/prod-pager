"""Build a confidence track record from one scorecard and test it on another (E25).

A report counts as right when its service and mechanism both match the
ground truth, whatever its status. The table is for the human approver
(bench/pagerops), never the agent.

    .venv/bin/python scripts/calibration.py TRAIN_CARD --condition-prefix glm- \\
        --test TEST_CARD --test-prefix glm-5.3-flash --out evidence/calibration-glm-e14.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

BINS = [(0.0, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.0)]


def rows(card: dict[str, Any], prefix: str) -> list[tuple[float, int]]:
    out = []
    for r in card["incidents"]:
        if not (r.get("condition") or "").startswith(prefix):
            continue
        if r.get("confidence") is None or not r.get("schema_and_citations_valid"):
            continue
        out.append((float(r["confidence"]), int(bool(r["field_service_primary"] and r["field_mechanism"]))))
    return out


def bin_of(conf: float) -> int:
    return next(i for i, (lo, hi) in enumerate(BINS) if lo <= conf < hi or (hi == 1.0 and conf == 1.0))


def table(data: list[tuple[float, int]]) -> list[dict[str, Any]]:
    out = []
    for i, (lo, hi) in enumerate(BINS):
        ys = [y for c, y in data if bin_of(c) == i]
        out.append({"lo": lo, "hi": hi, "right": sum(ys), "of": len(ys)})
    return out


def brier(data: list[tuple[float, int]], predict: Any) -> float:
    return sum((predict(c) - y) ** 2 for c, y in data) / len(data)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("train", type=Path)
    ap.add_argument("--condition-prefix", required=True)
    ap.add_argument("--test", type=Path, required=True)
    ap.add_argument("--test-prefix", required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    train = rows(json.loads(a.train.read_text()), a.condition_prefix)
    test = rows(json.loads(a.test.read_text()), a.test_prefix)
    bins = table(train)
    # Laplace-smoothed bin accuracy is the calibrated prediction.
    smooth = [(b["right"] + 1) / (b["of"] + 2) for b in bins]
    base = sum(y for _, y in train) / len(train)
    result = {
        "train": {"scorecard": a.train.name, "prefix": a.condition_prefix, "n": len(train)},
        "test": {"scorecard": a.test.name, "prefix": a.test_prefix, "n": len(test)},
        "bins": bins,
        "brier_test": {
            "raw_confidence": round(brier(test, lambda c: c), 4),
            "train_base_rate": round(brier(test, lambda c: base), 4),
            "binned_on_train": round(brier(test, lambda c: smooth[bin_of(c)]), 4),
        },
        "test_bins": table(test),
    }
    a.out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
