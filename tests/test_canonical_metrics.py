from anomaly_detection_python.canonical_metrics import metric_counts, rate
from anomaly_detection_python.result_mapping import (
    is_business_failure,
    is_traffic_indicator,
    is_technical_failure,
)


def test_canonical_metric_counts_preserve_existing_connected_semantics():
    rows = [
        {"result_code": "ANSWERED", "duration": 10, "employee_id": 1},
        {"result_code": "CALLBACK_REQUESTED", "duration": 20, "employee_id": 1},
        {"result_code": "BUSY", "duration": 5, "employee_id": 2},
        {"result_code": "503_CONGESTION", "duration": 2, "employee_id": 2},
        {"result_code": "NEW_UNKNOWN", "duration": 3, "employee_id": None},
    ]
    result = metric_counts(rows)
    assert result["calls_total"] == 5
    assert result["calls_answered"] == 1
    assert result["calls_connected"] == 2
    assert result["technical_failures"] == 1
    assert result["calls_failed"] == 1
    assert result["business_failures"] == 1
    assert result["unknown_results"] == 1
    assert result["n_employees"] == 2
    assert result["avg_duration"] == 8.0


def test_error_and_traffic_categories_are_separate():
    assert is_technical_failure("503_CONGESTION")
    assert is_business_failure("BUSY")
    assert is_traffic_indicator("DROP_TRAFFIC")
    assert not is_technical_failure("DROP_TRAFFIC")


def test_zero_denominator_is_unavailable():
    assert rate(0, 0) is None
    assert rate(2, 4) == 0.5
