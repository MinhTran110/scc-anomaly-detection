"""Shadow-only AD-5 model adaptation contracts and evaluation.

This module deliberately does not mutate a production model.  It builds a
small rolling baseline candidate from post-drift observations and evaluates it
against the unchanged current model on a separate holdout set.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
from math import sqrt
from statistics import mean, pstdev
from typing import Any, Callable, Iterable, Sequence


@dataclass(frozen=True)
class AdaptationCandidate:
    candidate_id: str
    parent_model: str
    algorithm: str
    feature: str
    window_size: int
    mean: float
    stddev: float
    created_at: str
    mode: str = "SHADOW_ONLY"

    def predict(self, value: float) -> bool:
        """Return a candidate anomaly decision using a fixed 3-sigma band."""
        scale = max(self.stddev, 1e-9)
        return abs(float(value) - self.mean) > 3.0 * scale


@dataclass(frozen=True)
class ModelMetrics:
    rows: int
    tp: int
    fp: int
    tn: int
    fn: int
    precision: float
    recall: float
    f1: float
    false_positive_rate: float
    missed_drift_rate: float


@dataclass(frozen=True)
class AdaptationEvaluation:
    candidate_id: str
    parent_model: str
    controller_action: str
    current: ModelMetrics
    candidate: ModelMetrics
    improvement_f1: float
    reduced_false_positive_rate: bool
    reduced_missed_drift_rate: bool
    recommendation: str
    accepted: bool = False
    mode: str = "SHADOW_ONLY"

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["current"] = asdict(self.current)
        result["candidate"] = asdict(self.candidate)
        return result


def _metrics(predictions: Sequence[bool], labels: Sequence[bool]) -> ModelMetrics:
    if len(predictions) != len(labels):
        raise ValueError("predictions and labels must have equal length")
    tp = sum(p and y for p, y in zip(predictions, labels))
    fp = sum(p and not y for p, y in zip(predictions, labels))
    tn = sum(not p and not y for p, y in zip(predictions, labels))
    fn = sum(not p and y for p, y in zip(predictions, labels))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return ModelMetrics(
        rows=len(labels), tp=tp, fp=fp, tn=tn, fn=fn,
        precision=precision, recall=recall, f1=f1,
        false_positive_rate=fp / (fp + tn) if fp + tn else 0.0,
        missed_drift_rate=fn / (tp + fn) if tp + fn else 0.0,
    )


def build_candidate(
    rows: Iterable[dict[str, Any]],
    *,
    parent_model: str = "P1_4_STATIC",
    feature: str = "technical_failure_rate",
    window_size: int = 32,
) -> AdaptationCandidate:
    """Build a candidate from a bounded post-drift adaptation window."""
    values = [float(row[feature]) for row in rows if row.get(feature) is not None]
    if len(values) < 2:
        raise ValueError("at least two adaptation observations are required")
    values = values[-window_size:]
    payload = f"{parent_model}|{feature}|{window_size}|{values!r}".encode()
    candidate_id = "adapt-" + sha256(payload).hexdigest()[:16]
    return AdaptationCandidate(
        candidate_id=candidate_id,
        parent_model=parent_model,
        algorithm="ROLLING_3SIGMA_BASELINE",
        feature=feature,
        window_size=len(values),
        mean=mean(values),
        stddev=pstdev(values),
        created_at=datetime.now(timezone.utc).isoformat(),
    )


def evaluate_candidate(
    candidate: AdaptationCandidate,
    holdout_rows: Sequence[dict[str, Any]],
    *,
    current_predictor: Callable[[dict[str, Any]], bool],
    controller_action: str = "OBSERVE",
    min_f1_improvement: float = 0.02,
) -> AdaptationEvaluation:
    """Compare current and candidate on unchanged labeled holdout data.

    Acceptance is only a review recommendation.  ``accepted`` remains false
    because this layer never promotes or mutates a production model.
    """
    labels = [bool(row["label"]) for row in holdout_rows]
    current_predictions = [bool(current_predictor(row)) for row in holdout_rows]
    candidate_predictions = [candidate.predict(float(row[candidate.feature])) for row in holdout_rows]
    current = _metrics(current_predictions, labels)
    adapted = _metrics(candidate_predictions, labels)
    improvement = adapted.f1 - current.f1
    qualifies = (
        improvement >= min_f1_improvement
        and adapted.false_positive_rate <= current.false_positive_rate
        and adapted.missed_drift_rate <= current.missed_drift_rate
    )
    return AdaptationEvaluation(
        candidate_id=candidate.candidate_id,
        parent_model=candidate.parent_model,
        controller_action=controller_action,
        current=current,
        candidate=adapted,
        improvement_f1=improvement,
        reduced_false_positive_rate=adapted.false_positive_rate <= current.false_positive_rate,
        reduced_missed_drift_rate=adapted.missed_drift_rate <= current.missed_drift_rate,
        recommendation="ACCEPT_CANDIDATE" if qualifies else "REJECT_CANDIDATE",
        accepted=False,
    )


@dataclass(frozen=True)
class TimeSlotAdaptationCandidate:
    """Versioned shadow baseline that adapts only approved drifted hour slots.

    Untouched hours remain identical to ``parent_hour_profiles`` and the
    previous version is recorded in ``rollback_version`` for instant revert.
    """

    candidate_id: str
    parent_version: str
    candidate_version: str
    rollback_version: str
    adapted_hours: tuple[int, ...]
    unchanged_hours: tuple[int, ...]
    hour_profiles: dict[str, dict[str, float]]
    z_threshold: float
    failure_rate_ceiling: float
    min_duration_floor: float
    created_at: str
    mode: str = "SHADOW_ONLY"

    def predict_row(self, row: dict[str, Any]) -> bool:
        """Predict anomaly on one event-time bucket using its hour profile."""
        hour_key = str(int(row["hour"]))
        profile = self.hour_profiles.get(hour_key)
        calls_total = float(row.get("total_calls", row.get("calls_total", 0.0)))
        failure_rate = float(row.get("technical_failure_rate", 0.0))
        duration = float(row.get("avg_duration_seconds", 60.0))

        # Hard call-outcome safety guards stay active regardless of volume shift.
        if failure_rate >= self.failure_rate_ceiling:
            return True
        if calls_total >= 50 and duration <= self.min_duration_floor:
            return True
        if profile is None:
            return False

        mu = float(profile["mean"])
        sd = max(float(profile["stddev"]), 10.0)
        return abs(calls_total - mu) > self.z_threshold * sd


def build_time_slot_candidate(
    parent_hour_profiles: dict[str, dict[str, float]],
    post_drift_rows_by_hour: dict[int, Sequence[dict[str, Any]]],
    *,
    parent_version: str = "baseline_v1",
    candidate_version: str = "baseline_v2_shadow",
    z_threshold: float = 2.5,
    failure_rate_ceiling: float = 0.20,
    min_duration_floor: float = 5.0,
) -> TimeSlotAdaptationCandidate:
    """Build a shadow candidate updating only the explicitly approved hours."""
    merged: dict[str, dict[str, float]] = {
        str(h): {"mean": float(p["mean"]), "stddev": float(p["stddev"])}
        for h, p in parent_hour_profiles.items()
    }
    adapted_hours: list[int] = []
    for hour, rows in sorted(post_drift_rows_by_hour.items()):
        clean_values = [
            float(r.get("total_calls", r.get("calls_total")))
            for r in rows
            if r.get("confirmed_anomaly") is not True
            and r.get("label_status") != "CONFIRMED"
            and (r.get("total_calls") is not None or r.get("calls_total") is not None)
        ]
        if len(clean_values) < 2:
            raise ValueError(f"hour={hour} requires at least 2 clean post-drift observations")
        merged[str(int(hour))] = {
            "mean": round(mean(clean_values), 4),
            "stddev": round(pstdev(clean_values), 4),
        }
        adapted_hours.append(int(hour))

    unchanged_hours = sorted(
        int(h) for h in merged.keys() if int(h) not in set(adapted_hours)
    )
    signature = f"{parent_version}|{candidate_version}|{adapted_hours}|{merged!r}".encode()
    candidate_id = "slot-adapt-" + sha256(signature).hexdigest()[:16]
    return TimeSlotAdaptationCandidate(
        candidate_id=candidate_id,
        parent_version=parent_version,
        candidate_version=candidate_version,
        rollback_version=parent_version,
        adapted_hours=tuple(adapted_hours),
        unchanged_hours=tuple(unchanged_hours),
        hour_profiles=merged,
        z_threshold=float(z_threshold),
        failure_rate_ceiling=float(failure_rate_ceiling),
        min_duration_floor=float(min_duration_floor),
        created_at=datetime.now(timezone.utc).isoformat(),
    )


def evaluate_time_slot_candidate(
    candidate: TimeSlotAdaptationCandidate,
    parent_hour_profiles: dict[str, dict[str, float]],
    holdout_rows: Sequence[dict[str, Any]],
    *,
    controller_action: str = "RECOMMEND_REVIEW",
    min_f1_improvement: float = 0.02,
) -> dict[str, Any]:
    """Compare parent vs time-slot candidate on an independent labeled holdout."""
    parent_baseline = TimeSlotAdaptationCandidate(
        candidate_id="parent-" + candidate.parent_version,
        parent_version=candidate.parent_version,
        candidate_version=candidate.parent_version,
        rollback_version=candidate.parent_version,
        adapted_hours=(),
        unchanged_hours=tuple(sorted(int(h) for h in parent_hour_profiles.keys())),
        hour_profiles={
            str(h): {"mean": float(p["mean"]), "stddev": float(p["stddev"])}
            for h, p in parent_hour_profiles.items()
        },
        z_threshold=candidate.z_threshold,
        failure_rate_ceiling=candidate.failure_rate_ceiling,
        min_duration_floor=candidate.min_duration_floor,
        created_at=candidate.created_at,
    )

    labels = [bool(row["label"]) for row in holdout_rows]
    current_preds = [parent_baseline.predict_row(row) for row in holdout_rows]
    candidate_preds = [candidate.predict_row(row) for row in holdout_rows]

    current_metrics = _metrics(current_preds, labels)
    candidate_metrics = _metrics(candidate_preds, labels)
    holdout_days = max(1, len({str(row.get("bucket_time", ""))[:10] for row in holdout_rows if row.get("bucket_time")}))

    # Verify untouched hours did not degrade.
    untouched_degraded = False
    by_hour: dict[str, dict[str, Any]] = {}
    for hour in sorted({int(row["hour"]) for row in holdout_rows}):
        idxs = [i for i, row in enumerate(holdout_rows) if int(row["hour"]) == hour]
        h_labels = [labels[i] for i in idxs]
        h_cur = _metrics([current_preds[i] for i in idxs], h_labels)
        h_cand = _metrics([candidate_preds[i] for i in idxs], h_labels)
        if hour in candidate.unchanged_hours and (h_cand.fp > h_cur.fp or h_cand.fn > h_cur.fn):
            untouched_degraded = True
        by_hour[str(hour)] = {
            "adapted": hour in candidate.adapted_hours,
            "current": asdict(h_cur),
            "candidate": asdict(h_cand),
        }

    improvement_f1 = candidate_metrics.f1 - current_metrics.f1
    qualifies = (
        controller_action == "RECOMMEND_REVIEW"
        and not untouched_degraded
        and improvement_f1 >= min_f1_improvement
        and candidate_metrics.false_positive_rate <= current_metrics.false_positive_rate
        and candidate_metrics.recall >= current_metrics.recall
    )
    return {
        "candidate_id": candidate.candidate_id,
        "parent_version": candidate.parent_version,
        "candidate_version": candidate.candidate_version,
        "rollback_version": candidate.rollback_version,
        "adapted_hours": list(candidate.adapted_hours),
        "unchanged_hours": list(candidate.unchanged_hours),
        "controller_action": controller_action,
        "untouched_hours_degraded": untouched_degraded,
        "current": {
            **asdict(current_metrics),
            "false_alarms_per_day": round(current_metrics.fp / holdout_days, 3),
        },
        "candidate": {
            **asdict(candidate_metrics),
            "false_alarms_per_day": round(candidate_metrics.fp / holdout_days, 3),
        },
        "by_hour": by_hour,
        "improvement_f1": round(improvement_f1, 6),
        "recommendation": "ACCEPT_CANDIDATE" if qualifies else "REJECT_CANDIDATE",
        "accepted": False,
        "model_update": False,
        "threshold_update": False,
        "mode": "SHADOW_ONLY",
    }
