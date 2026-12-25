from anomaly_detection_python.ad3_evaluation import compare_detectors, correction_metrics, delay_summary, detection_delays, label_buckets_by_intervals


def test_interval_labels_compare_detectors_and_delay():
    rows = [
        {"bucket_time": "2027-01-26T09:00:00+00:00", "static_candidate": False, "dynamic_candidate": False},
        {"bucket_time": "2027-01-26T09:15:00+00:00", "static_candidate": False, "dynamic_candidate": True},
        {"bucket_time": "2027-01-26T09:30:00+00:00", "static_candidate": True, "dynamic_candidate": True},
    ]
    labelled = label_buckets_by_intervals(rows, [{"scenario_id": "burst-1", "start_time": "2027-01-26T09:15:00+00:00", "end_time": "2027-01-26T09:45:00+00:00", "label": "ANOMALY"}])
    comparison = compare_detectors(labelled)
    assert comparison["static"]["fn"] == 1
    assert comparison["dynamic"]["recall"] == 1.0
    assert detection_delays(labelled)["burst-1"]["first_detection_delay_minutes"] == 0.0


def test_persistence_correction_and_delay_summaries_are_separate():
    rows = [
        {"bucket_time": "2027-01-26T09:15:00+00:00", "ground_truth": "ANOMALY", "dynamic_candidate": True, "persistent_candidate": False},
        {"bucket_time": "2027-01-26T09:30:00+00:00", "ground_truth": "ANOMALY", "dynamic_candidate": True, "persistent_candidate": True},
    ]
    delays = detection_delays(rows)
    assert delays["UNSCOPED"]["first_detection_delay_minutes"] == 0.0
    assert delays["UNSCOPED"]["persistence_delay_minutes"] == 15.0
    assert delays["UNSCOPED"]["persistence_confirmation_latency_minutes"] == 15.0
    assert delay_summary([0, 15, 30])["p95"] == 15.0
    correction = correction_metrics([{"revision_count": 1, "provisional_candidate": False, "corrected_candidate": True}])
    assert correction["decision_changes"] == 1
