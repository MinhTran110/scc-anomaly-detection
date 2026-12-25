from datetime import datetime

from anomaly_detection_python.duration_analytics import analyze, duration_summary
from anomaly_detection_python.mock_cdr_scenarios import MockCDRGenerator


def test_duration_quality_and_summary_are_explicit():
    rows = [
        {"start_time": "2027-01-01 09:00:00", "duration": 10, "result_code": "ANSWERED", "carrier": "VIETTEL"},
        {"start_time": "2027-01-01 09:00:00", "duration": 0, "result_code": "503_CONGESTION", "carrier": "VIETTEL"},
        {"start_time": "2027-01-01 09:00:00", "duration": None, "result_code": "ANSWERED", "carrier": "VNPT"},
        {"start_time": "2027-01-01 10:00:00", "duration": -1, "result_code": "BUSY", "carrier": "VNPT"},
    ]
    result = duration_summary(rows)
    assert result["quality"] == {"VALID_DURATION": 2, "MISSING_DURATION": 1, "INVALID_DURATION": 1}
    assert result["mean_seconds"] == 5
    assert result["zero_duration_records"] == 1


def test_hourly_carrier_error_and_data_driven_golden_hours():
    rows = MockCDRGenerator(seed=3, profile="diverse_irregular").generate_day(datetime(2027, 1, 5, 8)).records
    result = analyze(rows)
    assert result["global"]["hourly"]
    assert result["carrier"]["hourly"]
    assert result["error_code"]["hourly"]
    assert result["golden_hours"]
    assert all(0 <= item["hour"] <= 23 for item in result["golden_hours"])
