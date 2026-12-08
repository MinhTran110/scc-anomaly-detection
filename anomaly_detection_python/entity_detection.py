"""P1.4 shadow entity metrics and gates.

This module does not emit alerts or change System detection.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any
import math

try:
    from canonical_metrics import metric_counts, metric_rates
except ImportError:
    from anomaly_detection_python.canonical_metrics import metric_counts, metric_rates


def entity_observation(
    entity_type: str,
    entity_id: str,
    records: Iterable[Mapping[str, Any]],
    *,
    is_imputed: bool = False,
    min_volume: int = 20,
    min_failures: int = 5,
) -> dict[str, Any]:
    counts = metric_counts(records)
    rates = metric_rates(counts)
    coverage_status = "INSUFFICIENT_COVERAGE" if is_imputed or counts["calls_total"] == 0 else "OBSERVED"
    sample_status = (
        "INSUFFICIENT_SAMPLE"
        if coverage_status != "OBSERVED"
        or counts["calls_total"] < min_volume
        or counts["technical_failures"] < min_failures
        else "SUFFICIENT"
    )
    return {
        "entity_type": entity_type,
        "entity_id": entity_id,
        **counts,
        **rates,
        "coverage_status": coverage_status,
        "sample_status": sample_status,
        "candidate_status": "NOT_EVALUATED" if sample_status != "SUFFICIENT" else "ELIGIBLE",
    }


def carrier_shadow_observation(
    records: Iterable[Mapping[str, Any]],
    carrier: str,
    *,
    bucket_time: Any = None,
    min_volume: int = 20,
    min_failures: int = 5,
    baseline_technical_rate: float | None = None,
    baseline_margin: float = 0.0,
) -> dict[str, Any]:
    """Calculate a non-alerting carrier observation from raw CDR records.

    This function deliberately does not emit alerts, mutate state or alter
    System-level detection. It is the P1.4 shadow-mode contract.
    """
    normalized = str(carrier).strip() or "UNKNOWN"
    scoped = [
        row for row in records
        if (str(row.get("carrier")).strip() or "UNKNOWN") == normalized
    ]
    observation = entity_observation(
        "CARRIER",
        normalized,
        scoped,
        min_volume=min_volume,
        min_failures=min_failures,
    )
    observation["bucket_time"] = bucket_time
    observation["baseline_technical_rate"] = baseline_technical_rate
    observation["baseline_margin"] = baseline_margin
    if normalized == "UNKNOWN":
        observation["candidate_status"] = "DATA_QUALITY"
    elif observation["sample_status"] != "SUFFICIENT":
        observation["candidate_status"] = observation["sample_status"]
    elif baseline_technical_rate is not None:
        current = observation["technical_failure_rate"] or 0.0
        observation["candidate_status"] = (
            "CANDIDATE_LOCALIZED_DEGRADATION"
            if current > baseline_technical_rate + baseline_margin
            else "OBSERVED_NORMAL"
        )
    else:
        observation["candidate_status"] = "ELIGIBLE_NO_BASELINE"
    return observation


def wilson_lower_bound(successes: int, trials: int, z: float = 1.96) -> float | None:
    """Lower confidence bound for a binomial rate; None when no sample exists."""
    if trials <= 0:
        return None
    p = successes / trials
    z2 = z * z
    denominator = 1.0 + z2 / trials
    center = (p + z2 / (2.0 * trials)) / denominator
    spread = z * math.sqrt((p * (1.0 - p) / trials) + (z2 / (4.0 * trials * trials))) / denominator
    return max(0.0, center - spread)


def apply_carrier_baseline(
    observation: Mapping[str, Any],
    baseline_rate: float | None,
    *,
    margin: float = 0.05,
    min_lower_bound: float | None = None,
) -> dict[str, Any]:
    """Add a non-alerting baseline/Wilson decision to one observation."""
    result = dict(observation)
    failures = int(result.get("technical_failures", 0))
    total = int(result.get("calls_total", 0))
    lower = wilson_lower_bound(failures, total)
    result["wilson_lower_bound"] = lower
    result["baseline_technical_rate"] = baseline_rate
    if result.get("candidate_status") in {"INSUFFICIENT_SAMPLE", "INSUFFICIENT_COVERAGE", "DATA_QUALITY"}:
        return result
    if baseline_rate is None:
        result["candidate_status"] = "ELIGIBLE_NO_BASELINE"
    elif min_lower_bound is not None and (lower is None or lower < min_lower_bound):
        result["candidate_status"] = "OBSERVED_NORMAL"
    elif lower is not None and lower > baseline_rate + margin:
        result["candidate_status"] = "CANDIDATE_LOCALIZED_DEGRADATION"
    else:
        result["candidate_status"] = "OBSERVED_NORMAL"
    return result


def persistent_candidates(observations: Iterable[Mapping[str, Any]], required: int = 2) -> list[dict[str, Any]]:
    """Mark consecutive candidate observations without sending alerts."""
    required = max(1, int(required))
    streaks: dict[str, int] = {}
    output = []
    for observation in observations:
        item = dict(observation)
        entity = str(item.get("entity_id", ""))
        if item.get("candidate_status") == "CANDIDATE_LOCALIZED_DEGRADATION":
            streaks[entity] = streaks.get(entity, 0) + 1
        else:
            streaks[entity] = 0
        item["persistence_streak"] = streaks[entity]
        item["candidate_status"] = (
            "PERSISTENT_CANDIDATE"
            if streaks[entity] >= required
            else item.get("candidate_status")
        )
        output.append(item)
    return output


def update_shadow_state(
    previous: Mapping[str, Any] | None,
    observation: Mapping[str, Any],
    *,
    required_persistence: int = 2,
    recovery_buckets: int = 2,
) -> dict[str, Any]:
    """Advance one entity's non-alerting shadow lifecycle state."""
    old = dict(previous or {})
    current = dict(observation)
    status = current.get("candidate_status")
    old_status = old.get("state", "NORMAL")
    streak = int(old.get("persistence_streak", 0))
    recovery = int(old.get("recovery_streak", 0))
    if status in {"CANDIDATE_LOCALIZED_DEGRADATION", "PERSISTENT_CANDIDATE"}:
        streak += 1
        recovery = 0
        state = "PERSISTENT_CANDIDATE" if streak >= required_persistence else "CANDIDATE"
    elif status in {"OBSERVED_NORMAL", "ELIGIBLE_NO_BASELINE"}:
        recovery += 1
        state = "RECOVERING" if old_status in {"CANDIDATE", "PERSISTENT_CANDIDATE", "RECOVERING"} else "NORMAL"
        if recovery >= recovery_buckets and old_status in {"CANDIDATE", "PERSISTENT_CANDIDATE", "RECOVERING"}:
            state = "RESOLVED"
            streak = 0
    else:
        state = status or "NOT_EVALUATED"
        recovery = 0
    current.update({
        "state": state,
        "persistence_streak": streak,
        "recovery_streak": recovery,
        "previous_state": old_status,
    })
    return current


def correlate_shadow_candidates(observations: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Group same-bucket/error candidates without creating alerts."""
    rows = [dict(item) for item in observations]
    groups: dict[tuple[Any, Any], list[dict[str, Any]]] = {}
    for row in rows:
        if row.get("candidate_status") not in {"CANDIDATE_LOCALIZED_DEGRADATION", "PERSISTENT_CANDIDATE"}:
            continue
        key = (row.get("bucket_time"), row.get("error_signature", "TECHNICAL_FAILURE"))
        groups.setdefault(key, []).append(row)
    for key, members in groups.items():
        correlation_id = f"{key[0]}:{key[1]}"
        scope = "SYSTEM_CORRELATED" if len(members) > 1 else "ENTITY_LOCAL"
        for member in members:
            member["correlation_id"] = correlation_id
            member["correlation_scope"] = scope
    return rows
