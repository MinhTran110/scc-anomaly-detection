"""AD-5 quality evaluation across independent drift regimes.

The adaptation window contains the new regime. The labeled holdout contains
normal observations in that regime plus independent post-adaptation anomalies;
therefore adaptation is not rewarded for merely flagging the drift itself.
"""
from __future__ import annotations

import json
import random
from statistics import mean, pstdev
from pathlib import Path

from anomaly_detection_python.model_adaptation import build_candidate, evaluate_candidate


def current_p1_4_reference(row):
    return (
        float(row.get("technical_failure_rate", 0.0)) >= 0.30
        or float(row.get("total_calls", 0.0)) >= 550
    )


def scenario(name, feature, regime, anomaly, current_fields=None):
    current_fields = current_fields or {}
    adaptation = [{feature: value, **current_fields} for value in regime]
    holdout = []
    for value in regime[-4:]:
        holdout.append({feature: value, "label": False, **current_fields})
    for value in anomaly:
        holdout.append({feature: value, "label": True, **current_fields})
    candidate = build_candidate(adaptation, feature=feature, window_size=len(adaptation))
    evaluation = evaluate_candidate(
        candidate, holdout, current_predictor=current_p1_4_reference,
        controller_action="RECOMMEND_REVIEW",
    )
    return {"scenario": name, "feature": feature, "adaptation_rows": len(adaptation), **evaluation.to_dict()}


def scenario_windows(name, feature, regime, anomaly, *, windows=5, seed=20261223, current_fields=None):
    """Run independent seeded windows using the unchanged candidate contract."""
    rng = random.Random(seed)
    window_results = []
    for window_id in range(windows):
        # New values per window, with bounded perturbations that preserve the
        # scenario's regime. This is intentionally separate from the prior
        # single-window vectors.
        factor = 1.0 + rng.uniform(-0.08, 0.08)
        jittered_regime = [value * factor for value in regime]
        jittered_anomaly = [value * (1.0 + rng.uniform(-0.05, 0.05)) for value in anomaly]
        result = scenario(name, feature, jittered_regime, jittered_anomaly, current_fields)
        result["window_id"] = window_id + 1
        result["seed"] = seed + window_id
        window_results.append(result)
    f1s = [row["candidate"]["f1"] for row in window_results]
    precisions = [row["candidate"]["precision"] for row in window_results]
    recalls = [row["candidate"]["recall"] for row in window_results]
    improvements = [row["improvement_f1"] for row in window_results]
    return {
        "scenario": name,
        "feature": feature,
        "seed": seed,
        "window_count": windows,
        "windows": window_results,
        "stability": {
            "candidate_f1_mean": mean(f1s),
            "candidate_f1_stddev": pstdev(f1s),
            "candidate_precision_mean": mean(precisions),
            "candidate_recall_mean": mean(recalls),
            "incremental_value_mean": mean(improvements),
            "positive_incremental_windows": sum(value > 0 for value in improvements),
            "accepted_recommendation_windows": sum(row["recommendation"] == "ACCEPT_CANDIDATE" for row in window_results),
        },
    }


def main(output="p1_8_evidence/ad5_multi_drift_evaluation.json"):
    definitions = [
        {"scenario": "failure_rate_regime_shift", "feature": "technical_failure_rate", "regime": [0.10, 0.11, 0.12, 0.11, 0.10, 0.12, 0.11, 0.10], "anomaly": [0.30, 0.34, 0.32, 0.36]},
        {"scenario": "volume_regime_shift", "feature": "total_calls", "regime": [380, 400, 420, 390, 410, 400, 415, 395], "anomaly": [650, 700, 680, 720]},
        {"scenario": "duration_regime_shift", "feature": "avg_duration_seconds", "regime": [35, 36, 34, 35, 37, 33, 35, 36], "anomaly": [8, 5, 10, 7], "current_fields": {"total_calls": 400, "technical_failure_rate": 0.10}},
        {"scenario": "mixed_regime_shift", "feature": "technical_failure_rate", "regime": [0.10, 0.12, 0.11, 0.13, 0.12, 0.11, 0.12, 0.10], "anomaly": [0.32, 0.35, 0.30, 0.38], "current_fields": {"total_calls": 420}},
        {"scenario": "recovery_regime_shift", "feature": "technical_failure_rate", "regime": [0.08, 0.09, 0.10, 0.09, 0.08, 0.10, 0.09, 0.08], "anomaly": [0.22, 0.24, 0.23, 0.25]},
        {"scenario": "low_volume_regime_shift", "feature": "total_calls", "regime": [260, 270, 255, 265, 275, 260, 268, 262], "anomaly": [430, 450, 440, 460]},
    ]
    results = [scenario_windows(item["scenario"], item["feature"], item["regime"], item["anomaly"], current_fields=item.get("current_fields")) for item in definitions]
    accepted = sum(item["stability"]["accepted_recommendation_windows"] for item in results)
    report = {
        "protocol": "ad5.multi_drift_incremental_value.windows.v1",
        "mode": "OFFLINE_SHADOW_ONLY",
        "scenarios": results,
        "scenario_count": len(results),
        "windows_per_scenario": 5,
        "synthetic_seed": 20261223,
        "accepted_recommendations": accepted,
        "promotion_allowed": False,
        "model_update": False,
        "threshold_update": False,
        "limitations": [
            "Synthetic independent scenario matrix; not production labels.",
            "Recommendations require repeated real-world labeled windows before review.",
        ],
    }
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
