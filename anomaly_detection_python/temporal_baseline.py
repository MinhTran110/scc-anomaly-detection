"""Offline temporal baseline builder for AD-2.

This module is deliberately not imported by the producer or static detector.
It builds reproducible hour/day profiles from event-time buckets and supports
controlled, opt-in updates for shadow evaluation.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from statistics import mean, pstdev
from typing import Any, Iterable, Mapping

from .result_mapping import TECHNICAL_FAILURE_RESULTS


def _event_time(row: Mapping[str, Any]) -> datetime:
    value = row.get("start_time")
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime):
        raise ValueError("start_time is required as event time")
    return value


def _bucket_metrics(rows: list[Mapping[str, Any]]) -> dict[str, float | int]:
    total = len(rows)
    failures = sum(row.get("result_code") in TECHNICAL_FAILURE_RESULTS for row in rows)
    rate = failures / total if total else 0.0
    return {"calls_total": total, "technical_failures": failures, "failure_rate": rate}


def _profile(values: list[float], *, min_samples: int) -> dict[str, Any]:
    if len(values) < min_samples:
        return {"sample_count": len(values), "status": "INSUFFICIENT_SAMPLE"}
    avg = mean(values)
    sd = pstdev(values) if len(values) > 1 else 0.0
    return {
        "sample_count": len(values),
        "status": "SUFFICIENT",
        "mean": avg,
        "stddev": sd,
        "min": min(values),
        "max": max(values),
        "p05": sorted(values)[max(0, int((len(values) - 1) * 0.05))],
        "p50": sorted(values)[int((len(values) - 1) * 0.50)],
        "p95": sorted(values)[int((len(values) - 1) * 0.95)],
    }


def build_temporal_baseline(
    records: Iterable[Mapping[str, Any]],
    *,
    min_samples: int = 3,
    excluded_statuses: frozenset[str] = frozenset({"CONFIRMED"}),
) -> dict[str, Any]:
    """Build hour/day profiles from trusted event-time buckets only.

    A row with ``label_status`` in ``excluded_statuses`` is excluded from
    learning. Rows may provide calls_total/technical_failures directly, or
    raw CDR fields (one row per call).
    """
    buckets: dict[tuple[datetime, int, int], list[Mapping[str, Any]]] = defaultdict(list)
    for row in records:
        if row.get("label_status") in excluded_statuses or row.get("confirmed_anomaly") is True:
            continue
        event = _event_time(row)
        bucket = event.replace(minute=(event.minute // 15) * 15, second=0, microsecond=0)
        buckets[(bucket, event.hour, event.weekday())].append(row)

    observations = []
    for (bucket, hour, weekday), rows in sorted(buckets.items()):
        if "calls_total" in rows[0]:
            metric = {
                "calls_total": rows[0].get("calls_total", 0),
                "technical_failures": rows[0].get("technical_failures", 0),
                "failure_rate": rows[0].get("failure_rate", 0.0),
            }
        else:
            metric = _bucket_metrics(rows)
        observations.append({"bucket_time": bucket.isoformat(), "hour": hour, "day_of_week": weekday, **metric})

    by_hour: dict[int, list[dict[str, Any]]] = defaultdict(list)
    by_weekday: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for item in observations:
        by_hour[item["hour"]].append(item)
        by_weekday[item["day_of_week"]].append(item)

    def dimension_profile(groups):
        output = {}
        for key, items in sorted(groups.items()):
            output[str(key)] = {
                "volume": _profile([float(i["calls_total"]) for i in items], min_samples=min_samples),
                "failure_rate": _profile([float(i["failure_rate"]) for i in items], min_samples=min_samples),
            }
        return output

    return {
        "version": "ad2.temporal_baseline.v1",
        "event_time_field": "start_time",
        "bucket_minutes": 15,
        "min_samples": min_samples,
        "excluded_statuses": sorted(excluded_statuses),
        "observations": observations,
        "hour_of_day": dimension_profile(by_hour),
        "day_of_week": dimension_profile(by_weekday),
    }


def update_baseline(
    existing: Mapping[str, Any] | None,
    records: Iterable[Mapping[str, Any]],
    *,
    min_samples: int = 3,
    excluded_statuses: frozenset[str] = frozenset({"CONFIRMED"}),
) -> dict[str, Any]:
    """Rebuild an updated baseline from existing trusted observations plus rows.

    This is an explicit offline operation; it never mutates ``existing`` and
    does not update a model or production configuration in place.
    """
    prior = [
        {
            "start_time": row.get("bucket_time"),
            "calls_total": row.get("calls_total", 0),
            "technical_failures": row.get("technical_failures", 0),
            "failure_rate": row.get("failure_rate", 0.0),
        }
        for row in (existing or {}).get("observations", [])
    ]
    return build_temporal_baseline(
        [*prior, *list(records)], min_samples=min_samples, excluded_statuses=excluded_statuses
    )


def candidate_failure_threshold(
    baseline: Mapping[str, Any],
    *,
    hour: int,
    day_of_week: int,
    z: float = 2.0,
    minimum: float = 0.08,
    maximum: float = 0.40,
) -> dict[str, Any]:
    """Return a shadow-only threshold proposal from temporal failure profiles."""
    hour_profile = baseline.get("hour_of_day", {}).get(str(hour), {}).get("failure_rate", {})
    day_profile = baseline.get("day_of_week", {}).get(str(day_of_week), {}).get("failure_rate", {})
    profiles = [p for p in (hour_profile, day_profile) if p.get("status") == "SUFFICIENT"]
    if not profiles:
        return {"status": "INSUFFICIENT_BASELINE", "threshold": None}
    mean_rate = sum(float(p["mean"]) for p in profiles) / len(profiles)
    variability = sum(float(p["stddev"]) for p in profiles) / len(profiles)
    threshold = min(maximum, max(minimum, mean_rate + z * variability))
    return {
        "status": "CANDIDATE",
        "threshold": threshold,
        "baseline_mean_failure_rate": mean_rate,
        "baseline_mean_stddev": variability,
        "z": z,
        "hour": hour,
        "day_of_week": day_of_week,
    }


def compare_candidate_failure_rate(
    baseline: Mapping[str, Any],
    records: Iterable[Mapping[str, Any]],
    *,
    min_volume: int = 20,
) -> list[dict[str, Any]]:
    """Score raw event-time buckets without emitting or persisting alerts."""
    buckets: dict[datetime, list[Mapping[str, Any]]] = defaultdict(list)
    for row in records:
        event = _event_time(row)
        buckets[event.replace(minute=(event.minute // 15) * 15, second=0, microsecond=0)].append(row)
    output = []
    for bucket, rows in sorted(buckets.items()):
        metric = _bucket_metrics(rows)
        proposal = candidate_failure_threshold(
            baseline, hour=bucket.hour, day_of_week=bucket.weekday()
        )
        eligible = metric["calls_total"] >= min_volume and proposal["status"] == "CANDIDATE"
        output.append({
            "bucket_time": bucket.isoformat(),
            **metric,
            **proposal,
            "candidate_status": (
                "CANDIDATE_DYNAMIC_FAILURE" if eligible and metric["failure_rate"] >= proposal["threshold"]
                else "OBSERVED_NORMAL" if eligible else "NOT_EVALUATED"
            ),
        })
    return output
