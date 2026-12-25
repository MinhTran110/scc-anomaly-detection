"""Offline comparative evaluation gate for P1.4, AD-2, current ML and HST."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import hashlib
import joblib
from typing import Any, Iterable, Mapping


CURRENT_ML_SERVING_FEATURES = (
    "calls_total", "calls_failed", "error_rate", "avg_duration",
    "hour", "dayofweek", "sin_hour", "cos_hour",
    "calls_total_lag1", "rolling_mean_4", "rolling_std_4",
)


def artifact_compatibility(*, model_features: int | None, scaler_features: int | None, serving_features: int = len(CURRENT_ML_SERVING_FEATURES), training_features: int | None = None) -> dict[str, Any]:
    checks = {
        "model_matches_serving": model_features == serving_features,
        "scaler_matches_serving": scaler_features == serving_features,
        "training_matches_serving": training_features is None or training_features == serving_features,
    }
    return {"status": "READY" if all(checks.values()) else "UNAVAILABLE", "serving_features": serving_features, "model_features": model_features, "scaler_features": scaler_features, "training_features": training_features, "checks": checks}


def inspect_isolation_forest_artifact(model_path: str, scaler_path: str | None = None) -> dict[str, Any]:
    """Record current artifact facts without changing or retraining artifacts."""
    model_file = Path(model_path)
    model = joblib.load(model_file)
    result = {
        "model_path": str(model_file),
        "model_sha256": hashlib.sha256(model_file.read_bytes()).hexdigest(),
        "model_type": type(model).__module__ + "." + type(model).__name__,
        "n_features_in": getattr(model, "n_features_in_", None),
        "n_estimators": getattr(model, "n_estimators", None),
        "contamination": getattr(model, "contamination", None),
        "random_state": getattr(model, "random_state", None),
        "max_samples": getattr(model, "max_samples", None),
        "output_semantics": {"predict": "-1=ANOMALY, 1=NORMAL", "decision_function": "lower score is more anomalous"},
    }
    if scaler_path:
        scaler_file = Path(scaler_path)
        scaler = joblib.load(scaler_file)
        result["scaler"] = {"path": str(scaler_file), "sha256": hashlib.sha256(scaler_file.read_bytes()).hexdigest(), "type": type(scaler).__module__ + "." + type(scaler).__name__, "n_features_in": getattr(scaler, "n_features_in_", None), "used_by_isolation_forest": False}
    return result


def confusion(actual: list[str], predicted: list[str]) -> dict[str, Any]:
    pairs = [(a, p) for a, p in zip(actual, predicted) if a in {"NORMAL", "ANOMALY"} and p in {"NORMAL", "ANOMALY"}]
    tp = sum(a == p == "ANOMALY" for a, p in pairs); fp = sum(a == "NORMAL" and p == "ANOMALY" for a, p in pairs); fn = sum(a == "ANOMALY" and p == "NORMAL" for a, p in pairs); tn = sum(a == p == "NORMAL" for a, p in pairs)
    precision = tp / (tp + fp) if tp + fp else None; recall = tp / (tp + fn) if tp + fn else None
    return {"coverage": len(pairs), "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": precision, "recall": recall, "f1": 2 * precision * recall / (precision + recall) if precision is not None and recall is not None and precision + recall else None, "false_positive_rate": fp / (fp + tn) if fp + tn else None}


def compare_paths(rows: Iterable[Mapping[str, Any]], *, path_keys: Mapping[str, str] = None, ml_compatibility: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Compare precomputed path outputs on identical labelled rows.

    The function intentionally accepts outputs rather than invoking detectors;
    this prevents accidental production calls and makes feature provenance
    explicit. A path value is a boolean candidate flag.
    """
    source = list(rows)
    keys = path_keys or {"p1_4": "p1_4_candidate", "ad2": "ad2_candidate", "ml": "ml_candidate", "hst": "hst_candidate"}
    report = {"rows": len(source), "label_counts": dict(Counter(row.get("ground_truth", "UNKNOWN") for row in source)), "paths": {}}
    for name, key in keys.items():
        if name == "ml" and ml_compatibility and ml_compatibility.get("status") != "READY":
            report["paths"][name] = {"status": "UNAVAILABLE", "reason": "feature/artifact compatibility gate failed"}
            continue
        eligible = [row for row in source if row.get("ground_truth") in {"NORMAL", "ANOMALY"}]
        report["paths"][name] = {"status": "AVAILABLE", **confusion([row["ground_truth"] for row in eligible], ["ANOMALY" if row.get(key) else "NORMAL" for row in eligible])}
    return report
