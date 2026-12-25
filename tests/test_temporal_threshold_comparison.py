from anomaly_detection_python.temporal_baseline import (
    build_temporal_baseline,
    candidate_failure_threshold,
    compare_candidate_failure_rate,
)


def cdr(ts, result="ANSWERED"):
    return {"start_time": ts, "result_code": result}


def test_candidate_threshold_is_temporal_and_requires_sufficient_profiles():
    rows = []
    for day in ("2027-01-04", "2027-01-11", "2027-01-18"):
        rows += [cdr(f"{day}T09:00:00+00:00") for _ in range(9)]
        rows += [cdr(f"{day}T09:01:00+00:00", "503_CONGESTION")]
    baseline = build_temporal_baseline(rows, min_samples=3)
    result = candidate_failure_threshold(baseline, hour=9, day_of_week=0)
    assert result["status"] == "CANDIDATE"
    assert result["threshold"] >= result["baseline_mean_failure_rate"]
    assert candidate_failure_threshold(baseline, hour=23, day_of_week=6)["status"] == "INSUFFICIENT_BASELINE"


def test_comparison_is_shadow_only_and_applies_volume_gate():
    training = []
    for day in ("2027-01-04", "2027-01-11", "2027-01-18"):
        training += [cdr(f"{day}T09:00:00+00:00") for _ in range(20)]
    baseline = build_temporal_baseline(training, min_samples=3)
    evaluation = [cdr("2027-01-25T09:00:00+00:00", "503_CONGESTION") for _ in range(20)]
    result = compare_candidate_failure_rate(baseline, evaluation, min_volume=20)
    assert result[0]["candidate_status"] == "CANDIDATE_DYNAMIC_FAILURE"
    assert "alert" not in result[0]
