"""Shadow-only Learning Controller for ADWIN drift signals."""
from __future__ import annotations

from statistics import mean
from typing import Any, Iterable, Mapping


def assess_drift(signals: Iterable[dict[str, Any]], *, min_drift_signals: int = 2) -> dict[str, Any]:
    """Recommend review; never retrain or change thresholds."""
    rows = list(signals)
    drifted = []
    for row in rows:
        for name, result in row.get("signals", {}).items():
            if result.get("drift") is True:
                drifted.append({"bucket_time": row.get("bucket_time"), "signal": name})
    if len(drifted) >= min_drift_signals:
        action = "RECOMMEND_REVIEW"
    elif drifted:
        action = "OBSERVE"
    else:
        action = "SUPPRESS_UPDATE"
    return {
        "action": action,
        "drift_events": drifted,
        "drift_event_count": len(drifted),
        "model_update": False,
        "threshold_update": False,
        "mode": "SHADOW_ONLY",
        "reason": "ADWIN signals require reviewed validation before any baseline/model change",
    }


def assess_slot_adaptation(
    slot_drift_rows: Iterable[Mapping[str, Any]],
    post_drift_outcomes: Iterable[Mapping[str, Any]],
    *,
    hour: int,
    scope: str = "SYSTEM",
    entity_id: str = "SYSTEM",
    min_sustained_days: int = 3,
    max_healthy_failure_rate: float = 0.05,
    min_healthy_connection_rate: float = 0.45,
    min_healthy_duration_seconds: float = 15.0,
    noc_false_positive_reviews: int = 0,
    noc_confirmed_anomaly_reviews: int = 0,
) -> dict[str, Any]:
    """Decide whether a specific hour slot may build a shadow adaptation candidate.

    Guardrails prevent learning an ongoing outage or stuck auto-dialer as the
    new normal:
    - Any unhealthy call-outcome regime (high technical failure rate, collapsed
      connection rate, or bot-like very short duration) or confirmed NOC
      anomaly forces ``SUPPRESS_UPDATE``.
    - A healthy regime shift must persist across at least ``min_sustained_days``
      distinct calendar days in the post-drift window before recommending a
      shadow candidate for review.
    - Always keeps ``model_update=False``, ``threshold_update=False``, and
      ``mode="SHADOW_ONLY"``.
    """
    drift_rows = list(slot_drift_rows)
    outcomes = list(post_drift_outcomes)

    drift_events = [
        {
            "bucket_time": row.get("bucket_time"),
            "day": row.get("day"),
            "drifted_signals": list(row.get("drifted_signals", [])),
        }
        for row in drift_rows
        if row.get("drifted_signals")
    ]
    post_days = sorted({str(row.get("bucket_time", ""))[:10] for row in outcomes if row.get("bucket_time")})
    sustained_days = len(post_days)

    failure_rates = [float(r["technical_failure_rate"]) for r in outcomes if r.get("technical_failure_rate") is not None]
    connection_rates = [float(r["connection_rate"]) for r in outcomes if r.get("connection_rate") is not None]
    durations = [float(r["avg_duration_seconds"]) for r in outcomes if r.get("avg_duration_seconds") is not None]

    mean_failure = mean(failure_rates) if failure_rates else None
    mean_connection = mean(connection_rates) if connection_rates else None
    mean_duration = mean(durations) if durations else None

    health_violations: list[str] = []
    if noc_confirmed_anomaly_reviews > 0:
        health_violations.append(f"confirmed_noc_anomalies={noc_confirmed_anomaly_reviews}")
    if mean_failure is not None and mean_failure > max_healthy_failure_rate:
        health_violations.append(f"mean_technical_failure_rate={mean_failure:.4f}>{max_healthy_failure_rate}")
    if mean_connection is not None and mean_connection < min_healthy_connection_rate:
        health_violations.append(f"mean_connection_rate={mean_connection:.4f}<{min_healthy_connection_rate}")
    if mean_duration is not None and mean_duration < min_healthy_duration_seconds:
        health_violations.append(f"mean_avg_duration_seconds={mean_duration:.2f}<{min_healthy_duration_seconds}")

    if health_violations:
        action = "SUPPRESS_UPDATE"
        reason = "Unhealthy call outcomes detected; refusing to learn anomaly/outage as baseline"
    elif not drift_events and noc_false_positive_reviews < 3:
        action = "SUPPRESS_UPDATE"
        reason = "No drift detected in this hour slot"
    elif sustained_days < min_sustained_days:
        action = "OBSERVE"
        reason = f"Observed {sustained_days} post-drift day(s); need >= {min_sustained_days} sustained days before shadow candidate"
    else:
        action = "RECOMMEND_REVIEW"
        reason = (
            f"Sustained healthy regime shift at hour={hour:02d} across {sustained_days} days; "
            "eligible for shadow candidate build and holdout review"
        )

    return {
        "scope": scope,
        "entity_id": entity_id,
        "hour": hour,
        "action": action,
        "reason": reason,
        "drift_event_count": len(drift_events),
        "sustained_days": sustained_days,
        "min_sustained_days": min_sustained_days,
        "call_outcome_health": {
            "healthy": not health_violations,
            "mean_technical_failure_rate": round(mean_failure, 6) if mean_failure is not None else None,
            "mean_connection_rate": round(mean_connection, 6) if mean_connection is not None else None,
            "mean_avg_duration_seconds": round(mean_duration, 2) if mean_duration is not None else None,
            "violations": health_violations,
        },
        "noc_feedback": {
            "false_positive_reviews": int(noc_false_positive_reviews),
            "confirmed_anomaly_reviews": int(noc_confirmed_anomaly_reviews),
        },
        "model_update": False,
        "threshold_update": False,
        "mode": "SHADOW_ONLY",
    }
