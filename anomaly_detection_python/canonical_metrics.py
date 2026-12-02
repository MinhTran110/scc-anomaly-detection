"""Canonical derived metrics for a bucket of valid completed CDRs.

This module intentionally does not alter database schema or anomaly thresholds.
It gives Python consumers one set of formulas while preserving the existing
``calls_failed`` name as a technical-failure alias.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

try:
    from result_mapping import (
        BUSINESS_FAILURE_RESULTS, CONNECTED_RESULTS, TECHNICAL_FAILURE_RESULTS,
        is_answered, is_unknown_result,
    )
except ImportError:
    from anomaly_detection_python.result_mapping import (
        BUSINESS_FAILURE_RESULTS, CONNECTED_RESULTS, TECHNICAL_FAILURE_RESULTS,
        is_answered, is_unknown_result,
    )


def metric_counts(records: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    rows = list(records)
    result_codes = [row.get("result_code") for row in rows]
    total = len(rows)
    connected = sum(code in CONNECTED_RESULTS for code in result_codes)
    technical = sum(code in TECHNICAL_FAILURE_RESULTS for code in result_codes)
    business = sum(code in BUSINESS_FAILURE_RESULTS for code in result_codes)
    answered = sum(is_answered(code) for code in result_codes)
    unknown = sum(is_unknown_result(code) for code in result_codes)
    employees = {row.get("employee_id") for row in rows if row.get("employee_id") is not None}
    durations = [float(row["duration"]) for row in rows if row.get("duration") is not None]
    return {
        "calls_total": total,
        "calls_answered": answered,
        "calls_connected": connected,
        "calls_non_connected": total - connected,
        "technical_failures": technical,
        "calls_failed": technical,  # backward-compatible alias
        "business_failures": business,
        "unknown_results": unknown,
        "n_employees": len(employees),
        "avg_duration": round(sum(durations) / len(durations), 2) if durations else 0.0,
    }


def rate(numerator: int, denominator: int) -> float | None:
    """Return unavailable (None), not zero, when no denominator exists."""
    return numerator / denominator if denominator else None
