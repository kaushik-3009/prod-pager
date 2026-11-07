"""Tests for the compact tool-output summarisers in pageragent.summarize."""

import math

from pageragent.summarize import log_templates, summarize_series


def _series(values: list[float], step: float = 60.0) -> list[tuple[float, float]]:
    return [(i * step, v) for i, v in enumerate(values)]


def _rows(report: str) -> list[str]:
    return report.splitlines()[1:]


def _template_of(row: str) -> str:
    """Strip the leading count and the trailing example from one template row."""
    body = row.strip().split(" ", 1)[1]
    return body.split("  e.g. ")[0]


def test_flat_series_has_no_changes() -> None:
    out = summarize_series(_series([0.004] * 60), "cpu")
    assert out == "cpu n=60 first=0.004 last=0.004 min=0.004 p50=0.004 p99=0.004 max=0.004 nan=0 changes=[]"


def test_step_is_reported_at_its_offset() -> None:
    out = summarize_series(_series([0.004] * 30 + [0.3] * 30), "cpu")
    assert out == (
        "cpu n=60 first=0.004 last=0.3 min=0.004 p50=0.004 p99=0.3 max=0.3 nan=0 "
        "changes=[+1800s: 0.004->0.3 (x75)]"
    )


def test_change_from_zero_uses_from_zero_ratio() -> None:
    values = [0.0] * 15 + [5.0] * 15
    out = summarize_series(_series(values))
    assert "changes=[+900s: 0->5 (from 0)]" in out


def test_nan_values_are_counted_and_ignored_in_stats() -> None:
    out = summarize_series([(0.0, 1.0), (60.0, math.nan), (120.0, 3.0)])
    assert out == "n=3 first=1 last=3 min=1 p50=1 p99=3 max=3 nan=1 changes=[]"


def test_all_nan_series_reports_nan_stats() -> None:
    out = summarize_series([(0.0, math.nan), (60.0, math.nan)], "x")
    assert out == "x n=2 first=nan last=nan min=nan p50=nan p99=nan max=nan nan=2 changes=[]"


def test_nearest_rank_percentiles() -> None:
    out = summarize_series([(float(i), float(i)) for i in range(1, 101)])
    assert "p50=50 p99=99" in out


def test_empty_series() -> None:
    assert summarize_series([], "cpu") == "cpu n=0 (no data)"
    assert summarize_series([]) == "n=0 (no data)"


def test_fewer_than_ten_points_has_no_changes() -> None:
    out = summarize_series(_series([0.004] * 4 + [1.0] * 4))
    assert out.endswith("changes=[]")


def test_log_masking_of_uuid_ip_hex_numbers_and_quotes() -> None:
    line = (
        "GET /v1/items/3f2a9c1e-8b7d-4c6e-9f10-abcdef012345 from 10.0.0.7:8080 "
        "id=deadbeef12 temp -3.5 code 42 user \"alice smith\" tag 'x y' took 12.5ms"
    )
    out = log_templates([line])
    template = _template_of(_rows(out)[0])
    assert template == (
        'GET /v1/items/<uuid> from <ip> id=<hex> temp <n> code <n> user "<s>" tag "<s>" took <n>ms'
    )


def test_log_top_k_ordering_and_limit() -> None:
    lines = ["alpha 1"] * 2 + ["beta x"] * 5 + ["gamma y"] * 5 + ["delta z"]
    out = log_templates(lines, k=2)
    assert out.splitlines()[0] == "13 lines, 4 templates; top 2:"
    rows = _rows(out)
    assert [_template_of(r) for r in rows] == ["beta x", "gamma y"]
    assert rows[0].strip().startswith("5x beta x")


def test_log_default_k_is_fifteen() -> None:
    lines = [f"event kind{i} happened" for i in range(20)]
    out = log_templates(lines)
    assert out.splitlines()[0] == "20 lines, 20 templates; top 15:"
    assert len(_rows(out)) == 15


def test_log_empty_input() -> None:
    assert log_templates([]) == "0 lines"


def test_output_is_deterministic() -> None:
    values = [0.004] * 30 + [0.3] * 30
    assert summarize_series(_series(values)) == summarize_series(_series(values))
    lines = [f"req {i % 7} from {i % 3}" for i in range(50)]
    assert log_templates(lines) == log_templates(lines)
