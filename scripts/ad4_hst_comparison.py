"""Offline HST comparison with validation-only threshold selection."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.ws4_3_hst_offline import FEATURE_ORDER, HST_VERSION, experiment_id, run_prequential


def select_validation_threshold(outputs: list[dict[str, Any]], labels: dict[str, str]) -> float | None:
    """Choose a score threshold using validation rows only."""
    pairs = [(float(row["score"]), labels[row["observation_id"]]) for row in outputs if row.get("status") == "SCORED" and row.get("score") is not None and row["observation_id"] in labels]
    if not pairs:
        return None
    candidates = sorted({score for score, _ in pairs})
    best = None
    for threshold in candidates:
        predicted = ["ANOMALY" if score >= threshold else "NORMAL" for score, _ in pairs]
        actual = [label for _, label in pairs]
        tp = sum(a == p == "ANOMALY" for a, p in zip(actual, predicted))
        fp = sum(a == "NORMAL" and p == "ANOMALY" for a, p in zip(actual, predicted))
        fn = sum(a == "ANOMALY" and p == "NORMAL" for a, p in zip(actual, predicted))
        f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0
        candidate = (f1, -threshold, threshold)
        if best is None or candidate > best:
            best = candidate
    return best[2] if best else None


def apply_threshold(outputs: list[dict[str, Any]], threshold: float | None) -> list[dict[str, Any]]:
    return [{**row, "prediction": "ANOMALY" if threshold is not None and row.get("score") is not None and row["score"] >= threshold else "NORMAL" if row.get("score") is not None else "UNSCORED", "threshold": threshold} for row in outputs]


def evaluate_hst_split(rows: list[dict[str, Any]], *, validation_labels: dict[str, str], test_labels: dict[str, str], config: dict[str, Any]) -> dict[str, Any]:
    """Run one chronological HST stream; select threshold only on validation."""
    outputs = run_prequential(rows, config={**config, "experiment_id": experiment_id(config, config.get("dataset_id", "ad4"))})
    validation = [row for row in outputs if row["observation_id"] in validation_labels]
    threshold = select_validation_threshold(validation, validation_labels)
    test = [row for row in apply_threshold(outputs, threshold) if row["observation_id"] in test_labels]
    actual = [test_labels[row["observation_id"]] for row in test if row["prediction"] in {"NORMAL", "ANOMALY"}]
    predicted = [row["prediction"] for row in test if row["prediction"] in {"NORMAL", "ANOMALY"}]
    tp = sum(a == p == "ANOMALY" for a, p in zip(actual, predicted)); fp = sum(a == "NORMAL" and p == "ANOMALY" for a, p in zip(actual, predicted)); fn = sum(a == "ANOMALY" and p == "NORMAL" for a, p in zip(actual, predicted)); tn = sum(a == p == "NORMAL" for a, p in zip(actual, predicted))
    return {"model_family": "HST", "model_version": HST_VERSION, "feature_order": FEATURE_ORDER, "protocol": "score_before_update", "validation_rows": len(validation), "test_rows": len(test), "threshold_selected_from": "VALIDATION_ONLY", "threshold": threshold, "test_metrics": {"tp": tp, "fp": fp, "fn": fn, "tn": tn}, "outputs": test}


if __name__ == "__main__":
    raise SystemExit("Use this module from an offline evaluation runner.")
