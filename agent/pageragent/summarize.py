"""Shrink large tool outputs before they reach the model (DESIGN §7)."""

from __future__ import annotations

import math
import re
import statistics
from collections.abc import Sequence

_WINDOW = 5  # points on each side of a candidate change point
_MIN_POINTS_FOR_CHANGES = 10
_MAX_CHANGES = 3
_MAX_TEMPLATE_CHARS = 200
_MAX_EXAMPLE_CHARS = 160

_QUOTED_DOUBLE = re.compile(r'"[^"\n]*"')
_QUOTED_SINGLE = re.compile(r"'[^'\n]*'")
_UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b")
# 8+ hex digits containing at least one a-f letter; all-digit runs are numbers, not hex.
_HEX = re.compile(r"\b(?=[0-9a-fA-F]*[a-fA-F])[0-9a-fA-F]{8,}\b")
# Standalone numbers only: not glued to a word or a dotted identifier (v1.2.3, abc123).
_NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\d.]\d)")
_SPACE = re.compile(r"\s+")


def _median(values: Sequence[float]) -> float:
    return float(statistics.median(values))


def _nearest_rank(ordered: Sequence[float], pct: int) -> float:
    """Nearest-rank percentile of an already sorted, non-empty sequence."""
    rank = (pct * len(ordered) + 99) // 100  # ceil(pct / 100 * n)
    return ordered[max(rank, 1) - 1]


def _change_points(series: Sequence[tuple[float, float]]) -> list[tuple[float, float, float]]:
    """Up to _MAX_CHANGES level shifts as (timestamp, median_before, median_after).

    A candidate at index i compares the _WINDOW points before i with the _WINDOW points
    starting at i. Candidates that sit within _WINDOW points of each other form a cluster;
    each cluster keeps its largest shift (ties go to the middle of the cluster).
    """
    values = [v for _, v in series]
    m = len(values)
    if m < _MIN_POINTS_FOR_CHANGES:
        return []

    candidates: list[tuple[int, float, float, float]] = []  # (index, delta, med_b, med_a)
    for i in range(_WINDOW, m - _WINDOW + 1):
        before = values[i - _WINDOW : i]
        after = values[i : i + _WINDOW]
        med_b = _median(before)
        med_a = _median(after)
        mad_b = _median([abs(x - med_b) for x in before])
        threshold = max(3 * mad_b, 0.1 * abs(med_b), 1e-9)
        delta = abs(med_a - med_b)
        if delta > threshold:
            candidates.append((i, delta, med_b, med_a))

    clusters: list[list[tuple[int, float, float, float]]] = []
    for cand in candidates:
        if clusters and cand[0] - clusters[-1][-1][0] < _WINDOW:
            clusters[-1].append(cand)
        else:
            clusters.append([cand])

    best: list[tuple[int, float, float, float]] = []
    for cluster in clusters:
        top = max(c[1] for c in cluster)
        middle = (cluster[0][0] + cluster[-1][0]) / 2
        best.append(
            min(
                (c for c in cluster if c[1] == top),
                key=lambda c: (abs(c[0] - middle), c[0]),
            )
        )

    best.sort(key=lambda c: (-c[1], c[0]))
    chosen = sorted(best[:_MAX_CHANGES], key=lambda c: c[0])
    return [(series[idx][0], med_b, med_a) for idx, _, med_b, med_a in chosen]


def _format_change(origin: float, ts: float, before: float, after: float) -> str:
    offset = ts - origin
    offset_text = f"{offset:+.0f}s" if abs(offset) >= 1 else f"{offset:+.3g}s"
    ratio_text = "from 0" if before == 0 else f"x{after / before:.4g}"
    return f"{offset_text}: {before:.4g}->{after:.4g} ({ratio_text})"


def summarize_series(points: Sequence[tuple[float, float]], label: str = "") -> str:
    """One line per series: n, first/last, min/max/p50/p99 and change points.

    NaN values are excluded from the statistics and change detection but counted in ``nan=``.
    """
    prefix = f"{label} " if label else ""
    if not points:
        return f"{prefix}n=0 (no data)"

    clean = [(ts, v) for ts, v in points if not math.isnan(v)]
    nan_count = len(points) - len(clean)

    stats: dict[str, float]
    if clean:
        ordered = sorted(v for _, v in clean)
        stats = {
            "first": clean[0][1],
            "last": clean[-1][1],
            "min": ordered[0],
            "p50": _nearest_rank(ordered, 50),
            "p99": _nearest_rank(ordered, 99),
            "max": ordered[-1],
        }
    else:
        stats = dict.fromkeys(("first", "last", "min", "p50", "p99", "max"), math.nan)

    stats_text = " ".join(f"{key}={value:.4g}" for key, value in stats.items())
    origin = points[0][0]
    changes_text = ", ".join(
        _format_change(origin, ts, before, after) for ts, before, after in _change_points(clean)
    )
    return f"{prefix}n={len(points)} {stats_text} nan={nan_count} changes=[{changes_text}]"


def _template(line: str) -> str:
    """Mask variable parts of one whitespace-normalised log line."""
    text = _QUOTED_DOUBLE.sub('"<s>"', line)
    text = _QUOTED_SINGLE.sub('"<s>"', text)
    text = _UUID.sub("<uuid>", text)
    text = _IPV4.sub("<ip>", text)
    text = _HEX.sub("<hex>", text)
    return _NUMBER.sub("<n>", text)


def log_templates(lines: Sequence[str], k: int = 15) -> str:
    """Top-k log templates (numbers, ids, hex, quoted values masked) with counts.

    Templates are ranked by count, ties broken by first appearance. Each row shows the
    first original line (whitespace collapsed) as an example.
    """
    if not lines:
        return "0 lines"

    counts: dict[str, int] = {}
    examples: dict[str, str] = {}
    for line in lines:
        normalised = _SPACE.sub(" ", line).strip()
        template = _template(normalised)
        if template in counts:
            counts[template] += 1
        else:
            counts[template] = 1
            examples[template] = normalised

    distinct = len(counts)
    shown = sorted(counts.items(), key=lambda item: -item[1])[: max(0, min(k, distinct))]
    rows = [f"{len(lines)} lines, {distinct} templates; top {len(shown)}:"]
    for template, count in shown:
        rows.append(
            f"  {count}x {template[:_MAX_TEMPLATE_CHARS]}  e.g. {examples[template][:_MAX_EXAMPLE_CHARS]}"
        )
    return "\n".join(rows)
