"""Pure duration, hourly and data-driven Golden Hour analytics for DDE-4."""
from __future__ import annotations

from collections import Counter
from datetime import datetime
from statistics import mean, median
from typing import Any, Iterable, Mapping

from .result_mapping import TECHNICAL_FAILURE_RESULTS


def _hour(row: Mapping[str, Any]) -> int:
    value = row["start_time"]
    if isinstance(value, datetime):
        return value.hour
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).hour


def duration_quality(row: Mapping[str, Any]) -> str:
    duration = row.get("duration")
    if duration is None or duration == "":
        return "MISSING_DURATION"
    try:
        value = float(duration)
    except (TypeError, ValueError):
        return "INVALID_DURATION"
    if value < 0:
        return "INVALID_DURATION"
    return "VALID_DURATION"


def _valid_rows(rows: Iterable[Mapping[str, Any]]) -> tuple[list[Mapping[str, Any]], Counter]:
    valid = []
    quality = Counter()
    for row in rows:
        state = duration_quality(row)
        quality[state] += 1
        if state == "VALID_DURATION":
            valid.append(row)
    return valid, quality


def duration_summary(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    source = list(rows)
    valid, quality = _valid_rows(source)
    values = [float(row["duration"]) for row in valid]
    return {
        "records": len(source),
        "valid_records": len(valid),
        "quality": dict(quality),
        "min_seconds": min(values) if values else None,
        "max_seconds": max(values) if values else None,
        "mean_seconds": round(mean(values), 2) if values else None,
        "median_seconds": median(values) if values else None,
        "zero_duration_records": sum(value == 0 for value in values),
        "distribution_seconds": dict(Counter(int(value) for value in values)),
    }


def _metrics(rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    failures = sum(row.get("result_code") in TECHNICAL_FAILURE_RESULTS for row in rows)
    valid, quality = _valid_rows(rows)
    values = [float(row["duration"]) for row in valid]
    return {
        "calls_total": total,
        "technical_failures": failures,
        "failure_rate": failures / total if total else None,
        "duration": duration_summary(rows),
        "quality": dict(quality),
    }


def hourly_metrics(rows: Iterable[Mapping[str, Any]], *, dimension: str = "GLOBAL") -> dict[str, dict[str, Any]]:
    groups: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        if dimension == "GLOBAL":
            key = "GLOBAL"
        elif dimension == "CARRIER":
            key = str(row.get("carrier") or "UNKNOWN")
        elif dimension == "ERROR_CODE":
            key = str(row.get("result_code") or "UNKNOWN")
        else:
            raise ValueError("dimension must be GLOBAL, CARRIER or ERROR_CODE")
        groups.setdefault(key, []).append(row)
    output = {}
    for key, values in groups.items():
        by_hour: dict[str, list[Mapping[str, Any]]] = {}
        for row in values:
            by_hour.setdefault(str(_hour(row)), []).append(row)
        output[key] = {hour: _metrics(hour_rows) for hour, hour_rows in sorted(by_hour.items(), key=lambda item: int(item[0]))}
    return output


def golden_hours(rows: Iterable[Mapping[str, Any]], *, top_n: int = 2) -> list[dict[str, Any]]:
    """Return the busiest observed hours; no fixed business-hours assumption."""
    global_hour = hourly_metrics(rows).get("GLOBAL", {})
    ranked = sorted(global_hour.items(), key=lambda item: (-item[1]["calls_total"], int(item[0])))
    return [{"hour": int(hour), **metrics} for hour, metrics in ranked[:top_n]]


def analyze(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    source = list(rows)
    return {
        "global": {"duration": duration_summary(source), "hourly": hourly_metrics(source, dimension="GLOBAL")},
        "carrier": {"duration": {key: duration_summary([r for r in source if (r.get("carrier") or "UNKNOWN") == key]) for key in sorted({r.get("carrier") or "UNKNOWN" for r in source})}, "hourly": hourly_metrics(source, dimension="CARRIER")},
        "error_code": {"duration": {key: duration_summary([r for r in source if (r.get("result_code") or "UNKNOWN") == key]) for key in sorted({r.get("result_code") or "UNKNOWN" for r in source})}, "hourly": hourly_metrics(source, dimension="ERROR_CODE")},
        "golden_hours": golden_hours(source),
    }
