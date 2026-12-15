"""Read-only 15-minute bucket coverage validation for WS4.1."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

WINDOW = timedelta(minutes=15)


def align_start(value: datetime) -> datetime:
    value = value.astimezone(timezone.utc)
    return value.replace(minute=(value.minute // 15) * 15, second=0, microsecond=0)


def align_end(value: datetime) -> datetime:
    start = align_start(value)
    return start if value == start else start + WINDOW


def expected_buckets(snapshot_start: datetime, snapshot_end: datetime) -> list[datetime]:
    """Return every bucket intersecting the half-open requested interval."""
    start, end = align_start(snapshot_start), align_end(snapshot_end)
    output = []
    cursor = start
    while cursor < end:
        output.append(cursor)
        cursor += WINDOW
    return output


def classify_bucket(
    aggregate_rows: list[dict[str, Any]],
    raw_row: dict[str, Any] | None,
) -> tuple[str, str]:
    """Apply precedence: INVALID, IMPUTED, OBSERVED(_ZERO), MISSING."""
    if len(aggregate_rows) > 1:
        return "INVALID", "duplicate aggregate records"
    aggregate = aggregate_rows[0] if aggregate_rows else None
    raw_count = None if raw_row is None else raw_row.get("valid_raw_count")
    raw_evidence = raw_row is not None and raw_count > 0
    raw_zero_evidence = raw_row is not None and raw_count == 0
    if aggregate and aggregate.get("is_imputed") and raw_evidence:
        return "INVALID", "imputed aggregate contradicts valid raw CDR evidence"
    if aggregate and aggregate.get("is_imputed"):
        return "IMPUTED", "aggregate is_imputed=true and no valid raw CDR evidence"
    if aggregate and not raw_evidence and not raw_zero_evidence and not aggregate.get("is_imputed"):
        return "INVALID", "aggregate exists without valid raw CDR evidence"
    if raw_evidence and not aggregate:
        return "INVALID", "valid raw CDR evidence exists without aggregate record"
    if raw_zero_evidence and aggregate and aggregate.get("calls_total", 0) == 0:
        return "OBSERVED_ZERO", "source coverage record and aggregate both report zero traffic"
    if not aggregate and not raw_evidence and not raw_zero_evidence:
        return "MISSING", "no aggregate record and no valid raw CDR evidence"
    return "OBSERVED", "valid raw CDR evidence and aggregate record exist"


def build_coverage(snapshot_start: datetime, snapshot_end: datetime, aggregates: list[dict[str, Any]], raw: list[dict[str, Any]]) -> dict[str, Any]:
    buckets = expected_buckets(snapshot_start, snapshot_end)
    aggregate_by: dict[datetime, list[dict[str, Any]]] = {bucket: [] for bucket in buckets}
    # Absence of a raw grouping row means no source evidence; it is not an
    # observed zero bucket. Explicit zero rows may be supplied by a fixture or
    # a future source-coverage query and are handled separately.
    raw_by: dict[datetime, dict[str, Any]] = {}
    for row in aggregates:
        bucket = row["bucket_time"].astimezone(timezone.utc)
        aggregate_by.setdefault(bucket, []).append(row)
    for row in raw:
        bucket = row["bucket_time"].astimezone(timezone.utc)
        raw_by.setdefault(bucket, {"raw_count": 0, "valid_raw_count": 0})
        raw_by[bucket]["raw_count"] += int(row.get("raw_count", 0))
        raw_by[bucket]["valid_raw_count"] += int(row.get("valid_raw_count", 0))
    details = []
    for bucket in buckets:
        classification, reason = classify_bucket(aggregate_by.get(bucket, []), raw_by.get(bucket))
        details.append({"bucket_time": bucket.isoformat(), "classification": classification, "reason": reason, "aggregate_present": bool(aggregate_by.get(bucket)), "aggregate_record_count": len(aggregate_by.get(bucket, [])), "aggregate_calls_total": aggregate_by.get(bucket, [{}])[0].get("calls_total") if aggregate_by.get(bucket) else None, "aggregate_is_imputed": aggregate_by.get(bucket, [{}])[0].get("is_imputed") if aggregate_by.get(bucket) else None, "raw_row_count": raw_by.get(bucket, {}).get("raw_count", 0), "valid_raw_cdr_count": raw_by.get(bucket, {}).get("valid_raw_count", 0), "source_references": ["public.call_timeseries", "public.calls_stream"]})
    counts = {name: sum(item["classification"] == name for item in details) for name in ("OBSERVED", "OBSERVED_ZERO", "MISSING", "IMPUTED", "INVALID")}
    observed = counts["OBSERVED"] + counts["OBSERVED_ZERO"]
    return {"snapshot_start": align_start(snapshot_start).isoformat(), "snapshot_end": align_end(snapshot_end).isoformat(), "timezone": "UTC", "window_minutes": 15, "expected_bucket_count": len(details), "observed_bucket_count": observed, "observed_zero_bucket_count": counts["OBSERVED_ZERO"], "missing_bucket_count": counts["MISSING"], "imputed_bucket_count": counts["IMPUTED"], "invalid_bucket_count": counts["INVALID"], "coverage_ratio": observed / len(details) if details else 0.0, "classification_precedence": ["INVALID", "IMPUTED", "OBSERVED_ZERO", "OBSERVED", "MISSING"], "buckets": details}
