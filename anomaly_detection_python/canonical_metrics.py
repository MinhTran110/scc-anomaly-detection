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


def metric_rates(counts: Mapping[str, int]) -> dict[str, float | None]:
    """Return explicitly named rates with a shared total-call denominator."""
    total = counts.get("calls_total", 0)
    technical = counts.get("technical_failures", counts.get("calls_failed", 0))
    return {
        "answer_rate": rate(counts.get("calls_answered", 0), total),
        "connection_rate": rate(counts.get("calls_connected", 0), total),
        "technical_failure_rate": rate(technical, total),
        "business_failure_rate": rate(counts.get("business_failures", 0), total),
        "unknown_result_rate": rate(counts.get("unknown_results", 0), total),
    }


def error_rates(error_counts: Mapping[str, int], total_calls: int, technical_failures: int) -> dict[str, dict[str, float | None]]:
    """Separate error rate over all traffic from error share within failures."""
    return {
        code: {
            "error_code_rate": rate(count, total_calls),
            "error_code_share": rate(count, technical_failures),
        }
        for code, count in error_counts.items()
    }


def rate(numerator: int, denominator: int) -> float | None:
    """Return unavailable (None), not zero, when no denominator exists."""
    return numerator / denominator if denominator else None


def normalize_carrier(value: Any) -> str:
    """Normalize a carrier dimension without inventing aliases."""
    text = "" if value is None else str(value).strip()
    return text or "UNKNOWN"


def technical_detail_counts(records: Iterable[Mapping[str, Any]]) -> dict[tuple[Any, str, str], int]:
    """Build detail counts at bucket/carrier/technical-error grain."""
    counts: dict[tuple[Any, str, str], int] = {}
    for row in records:
        code = row.get("result_code")
        if code not in TECHNICAL_FAILURE_RESULTS:
            continue
        key = (row.get("bucket_time"), normalize_carrier(row.get("carrier")), str(code))
        counts[key] = counts.get(key, 0) + 1
    return counts


def detail_rollups(detail_counts: Mapping[tuple[Any, str, str], int]) -> dict[str, dict[tuple[Any, str], int]]:
    """Return carrier and error rollups derived from one detail source."""
    carrier: dict[tuple[Any, str], int] = {}
    error: dict[tuple[Any, str], int] = {}
    for (bucket, carrier_name, error_code), count in detail_counts.items():
        carrier[(bucket, carrier_name)] = carrier.get((bucket, carrier_name), 0) + count
        error[(bucket, error_code)] = error.get((bucket, error_code), 0) + count
    return {"carrier": carrier, "error": error}
