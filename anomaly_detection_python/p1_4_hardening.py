"""Pure shadow-only contracts for P1.4 hardening."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any, Mapping

ENTITY_TYPES = frozenset({"SYSTEM", "CARRIER", "CAMPAIGN"})
REVIEW_LABELS = frozenset({"CONFIRMED", "FALSE_POSITIVE", "INCONCLUSIVE"})
UNREVIEWED = "UNREVIEWED"
UNKNOWN_ERROR = "UNKNOWN_UNCLASSIFIED"


def require_utc(value: datetime | None, name: str) -> datetime | None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise ValueError(f"{name} must be timezone-aware UTC")
    return value.astimezone(timezone.utc) if value is not None else None


def normalize_error_signature(value: Any) -> str:
    text = str(value or "").strip()
    return text or UNKNOWN_ERROR


def _digest(parts: tuple[str, ...], prefix: str) -> str:
    return prefix + sha256("|".join(parts).encode("utf-8")).hexdigest()[:32]


def incident_identity(entity_type: str, entity_id: Any, start_time: datetime, error_signature: Any = None) -> str:
    if entity_type not in ENTITY_TYPES:
        raise ValueError("unsupported entity_type")
    start = require_utc(start_time, "start_time")
    return _digest((entity_type, str(entity_id or ""), start.isoformat(), normalize_error_signature(error_signature)), "GT-")


def candidate_identity(entity_type: str, entity_id: Any, metric: str, bucket_time: datetime, evaluation_version: str = "v1") -> str:
    bucket = require_utc(bucket_time, "bucket_time")
    return _digest((entity_type, str(entity_id or ""), metric, bucket.isoformat(), evaluation_version), "CAND-")


@dataclass(frozen=True)
class Incident:
    incident_key: str
    entity_type: str
    entity_id: str | None
    start_time: datetime
    end_time: datetime | None = None
    error_signature: str | None = None
    review_label: str = UNREVIEWED

    def __post_init__(self) -> None:
        if self.entity_type not in ENTITY_TYPES:
            raise ValueError("unsupported entity_type")
        require_utc(self.start_time, "start_time")
        require_utc(self.end_time, "end_time")
        if self.end_time is not None and self.end_time < self.start_time:
            raise ValueError("end_time precedes start_time")
        if self.review_label != UNREVIEWED and self.review_label not in REVIEW_LABELS:
            raise ValueError("invalid review_label")


def review_incident(incident: Incident, label: str) -> Incident:
    if label not in REVIEW_LABELS:
        raise ValueError("invalid review label")
    return replace(incident, review_label=label)


@dataclass(frozen=True)
class ShadowState:
    state: str = "NORMAL"
    persistence_streak: int = 0
    recovery_streak: int = 0
    last_evaluation_id: str | None = None


def advance_shadow_state(previous: ShadowState, observation: Mapping[str, Any], evaluation_id: str, required_persistence: int = 2, recovery_buckets: int = 2) -> ShadowState:
    if previous.last_evaluation_id == evaluation_id:
        return previous
    status = observation.get("candidate_status")
    streak, recovery, state = previous.persistence_streak, previous.recovery_streak, previous.state
    if status in {"CANDIDATE_LOCALIZED_DEGRADATION", "PERSISTENT_CANDIDATE"}:
        streak += 1; recovery = 0
        state = "PERSISTENT_CANDIDATE" if streak >= required_persistence else "CANDIDATE"
    elif status in {"OBSERVED_NORMAL", "ELIGIBLE_NO_BASELINE"}:
        recovery += 1
        state = "RECOVERING" if previous.state in {"CANDIDATE", "PERSISTENT_CANDIDATE", "RECOVERING"} else "NORMAL"
        if recovery >= recovery_buckets and previous.state in {"CANDIDATE", "PERSISTENT_CANDIDATE", "RECOVERING"}:
            state, streak = "RESOLVED", 0
    else:
        state, recovery = status or "NOT_EVALUATED", 0
    return ShadowState(state, streak, recovery, evaluation_id)


def advance_alert(previous: Mapping[str, Any] | None, condition: str, observed_at: datetime) -> dict[str, Any]:
    now = require_utc(observed_at, "observed_at")
    result = dict(previous or {})
    result.setdefault("state", "OPEN")
    result.setdefault("first_detected_at", now)
    result["last_observed_at"] = now
    if condition == "healthy" and result["state"] in {"OPEN", "ACKNOWLEDGED"}:
        result["state"] = "RECOVERING"
    elif condition == "anomalous" and result["state"] == "RECOVERING":
        result["state"] = "OPEN"
    return result


def latency_measurements(timestamps: Mapping[str, datetime | None]) -> dict[str, float | None]:
    values = {key: require_utc(value, key) for key, value in timestamps.items()}
    pairs = {"event_time_delay": ("event_time", "detection_evaluation_at"), "ingestion_latency": ("received_at", "processed_at"), "processing_latency": ("processed_at", "aggregation_completed_at"), "aggregation_latency": ("aggregation_completed_at", "detection_evaluation_at"), "alert_persistence_latency": ("detection_evaluation_at", "alert_created_at"), "alert_delivery_latency": ("alert_created_at", "alert_delivered_at")}
    return {name: None if values.get(a) is None or values.get(b) is None else max(0.0, (values[b] - values[a]).total_seconds()) for name, (a, b) in pairs.items()}
