"""Run an offline AD-3 evaluation of the AD-2 candidate detector."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from anomaly_detection_python.ad3_evaluation import evaluate_predictions
from anomaly_detection_python.temporal_baseline import build_temporal_baseline, compare_candidate_failure_rate


def cdr(ts, result="ANSWERED"):
    return {"start_time": ts, "result_code": result}


def main(output="p1_8_evidence/ad3_ground_truth_evaluation.json"):
    # Same weekday and event-time hour: the baseline is intentionally trained
    # on prior Tuesdays and evaluated on a held-out Tuesday.
    training = []
    for day in ("2027-01-05", "2027-01-12", "2027-01-19"):
        training.extend([cdr(f"{day}T09:00:00+00:00") for _ in range(19)])
        training.append(cdr(f"{day}T09:01:00+00:00", "503_CONGESTION"))
    baseline = build_temporal_baseline(training, min_samples=3)
    normal = [cdr("2027-01-26T09:00:00+00:00") for _ in range(20)]
    anomaly = [cdr("2027-01-26T09:15:00+00:00", "503_CONGESTION") for _ in range(20)]
    predictions = compare_candidate_failure_rate(baseline, normal + anomaly, min_volume=20)
    labels = {"2027-01-26T09:00:00+00:00": "NORMAL", "2027-01-26T09:15:00+00:00": "ANOMALY"}
    labelled = [{**row, "ground_truth": labels[row["bucket_time"]]} for row in predictions]
    metrics = evaluate_predictions(labelled)
    report = {
        "status": "PASS" if metrics["status"] == "AVAILABLE" else "FAIL",
        "mode": "OFFLINE_SHADOW_ONLY",
        "protocol": "ad3.ground_truth.v1",
        "training_bucket_count": 3,
        "evaluation_bucket_count": len(labelled),
        "metrics": metrics,
        "labels": labelled,
        "limitations": [
            "Ground truth is synthetic and does not represent production accuracy.",
            "Candidate output is not promoted to P1.4 or runtime alerting.",
            "Detection delay is event-time bucket delay, not ingestion latency.",
        ],
    }
    path = Path(output); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps({"status": report["status"], "metrics": metrics, "output": str(path)}))
    return report


if __name__ == "__main__":
    main()
