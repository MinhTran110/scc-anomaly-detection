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
