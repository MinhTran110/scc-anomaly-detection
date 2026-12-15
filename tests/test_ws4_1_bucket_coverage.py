from datetime import datetime, timezone, timedelta

from scripts.ws4_1_bucket_coverage import build_coverage, expected_buckets

UTC = timezone.utc


def t(h, m):
    return datetime(2026, 12, 15, h, 0, tzinfo=UTC) + timedelta(minutes=m)


def agg(at, total=1, imputed=False):
    return {"bucket_time": at, "calls_total": total, "is_imputed": imputed}


def raw(at, count=1, valid=None):
    return {"bucket_time": at, "raw_count": count, "valid_raw_count": count if valid is None else valid}


def test_complete_timeline_and_observed_zero():
    result = build_coverage(t(10, 0), t(10, 30), [agg(t(10, 0)), agg(t(10, 15), 0)], [raw(t(10, 0)), raw(t(10, 15), 0, 0)])
    assert result["expected_bucket_count"] == 2
    assert result["observed_bucket_count"] == 2
    assert result["observed_zero_bucket_count"] == 1


def test_missing_neighbor_and_boundary_alignment():
    result = build_coverage(t(10, 1), t(10, 29), [agg(t(10, 0))], [raw(t(10, 0))])
    assert [b["bucket_time"] for b in result["buckets"]] == ["2026-12-15T10:00:00+00:00", "2026-12-15T10:15:00+00:00"]
    assert result["missing_bucket_count"] == 1


def test_imputed_and_contradictory_imputed_precedence():
    result = build_coverage(t(10, 0), t(10, 30), [agg(t(10, 0), 0, True), agg(t(10, 15), 0, True)], [raw(t(10, 0), 0, 0), raw(t(10, 15), 2, 2)])
    by = {row["bucket_time"]: row for row in result["buckets"]}
    assert by["2026-12-15T10:00:00+00:00"]["classification"] == "IMPUTED"
    assert by["2026-12-15T10:15:00+00:00"]["classification"] == "INVALID"


def test_aggregate_only_raw_only_duplicates_and_no_zero_conversion():
    result = build_coverage(t(10, 0), t(10, 60), [agg(t(10, 0)), agg(t(10, 15)), agg(t(10, 15))], [raw(t(10, 30)), raw(t(10, 45))])
    classes = [row["classification"] for row in result["buckets"]]
    assert classes == ["INVALID", "INVALID", "INVALID", "INVALID"]
    assert result["missing_bucket_count"] == 0


def test_every_bucket_has_independent_raw_and_aggregate_visibility():
    result = build_coverage(t(10, 0), t(10, 30), [agg(t(10, 0))], [raw(t(10, 15))])
    first, second = result["buckets"]
    assert first["aggregate_present"] and first["valid_raw_cdr_count"] == 0
    assert not second["aggregate_present"] and second["valid_raw_cdr_count"] == 1
