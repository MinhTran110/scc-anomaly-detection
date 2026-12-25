from anomaly_detection_python.ad3_evaluation import evaluate_predictions, recovery_metrics


def test_ground_truth_metrics_and_detection_delay():
    rows = [
        {"bucket_time": "2027-01-26T09:00:00+00:00", "ground_truth": "NORMAL", "candidate_status": "OBSERVED_NORMAL"},
        {"bucket_time": "2027-01-26T09:15:00+00:00", "ground_truth": "ANOMALY", "candidate_status": "CANDIDATE_DYNAMIC_FAILURE"},
        {"bucket_time": "2027-01-26T09:30:00+00:00", "ground_truth": "UNKNOWN", "candidate_status": "CANDIDATE_DYNAMIC_FAILURE"},
    ]
    result = evaluate_predictions(rows)
    assert result["tp"] == 1
    assert result["fp"] == 0
    assert result["recall"] == 1.0
    assert result["detection_delay_minutes"] == 0.0
    assert result["excluded"] == 1
    assert result["excluded_by_label"] == {"UNKNOWN": 1}


def test_recovery_is_not_counted_as_normal():
    result = evaluate_predictions([
        {"bucket_time": "2027-01-26T09:00:00+00:00", "ground_truth": "RECOVERY", "candidate_status": "OBSERVED_NORMAL"},
        {"bucket_time": "2027-01-26T09:15:00+00:00", "ground_truth": "NORMAL", "candidate_status": "OBSERVED_NORMAL"},
    ])
    assert result["coverage"] == 1
    assert result["label_counts"] == {"RECOVERY": 1, "NORMAL": 1}
    recovery = recovery_metrics([
        {"ground_truth": "RECOVERY", "recovery_status": "RECOVERED", "recovery_delay_minutes": 15},
        {"ground_truth": "RECOVERY", "recovery_status": "UNRESOLVED"},
    ])
    assert recovery["recovered_buckets"] == 1
    assert recovery["unresolved_buckets"] == 1
    assert recovery["recovery_rate"] == 0.5
