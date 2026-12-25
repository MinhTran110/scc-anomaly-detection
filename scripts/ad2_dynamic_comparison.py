"""Create an offline comparison artifact for the AD-2 threshold proposal."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from anomaly_detection_python.mock_cdr_scenarios import MockCDRGenerator
from anomaly_detection_python.temporal_baseline import build_temporal_baseline, compare_candidate_failure_rate


def main(output="p1_8_evidence/ad2_dynamic_threshold_comparison.json"):
    generator = MockCDRGenerator(seed=20261217, profile="diverse_irregular")
    training = []
    for offset in range(3):
        training.extend(generator.generate_day(datetime(2027, 1, 5) + timedelta(days=offset),).records)
    evaluation = generator.generate_day(datetime(2027, 1, 8)).records
    baseline = build_temporal_baseline(training, min_samples=1)
    comparison = compare_candidate_failure_rate(baseline, evaluation)
    report = {
        "status": "PASS",
        "mode": "OFFLINE_SHADOW_ONLY",
        "baseline_version": baseline["version"],
        "candidate_version": "ad2.dynamic_failure_rate.v1",
        "training_records": len(training),
        "evaluation_records": len(evaluation),
        "candidate_buckets": sum(row["candidate_status"] == "CANDIDATE_DYNAMIC_FAILURE" for row in comparison),
        "normal_buckets": sum(row["candidate_status"] == "OBSERVED_NORMAL" for row in comparison),
        "not_evaluated_buckets": sum(row["candidate_status"] == "NOT_EVALUATED" for row in comparison),
        "comparison": comparison,
        "limitations": [
            "Candidate thresholds are not production thresholds.",
            "No alerts, persistence state or runtime detector is invoked.",
            "This artifact is not a Precision/Recall/F1 evaluation; AD-3 labels are required.",
        ],
    }
    path = Path(output); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps({"status": report["status"], "candidate_buckets": report["candidate_buckets"], "output": str(path)}))
    return report


if __name__ == "__main__":
    main()
