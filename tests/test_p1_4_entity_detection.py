from anomaly_detection_python.canonical_metrics import error_rates, metric_rates
from anomaly_detection_python.entity_detection import entity_observation


def test_answered_connected_and_technical_rates_are_distinct():
    counts = {
        "calls_total": 10,
        "calls_answered": 4,
        "calls_connected": 7,
        "technical_failures": 2,
        "business_failures": 1,
        "unknown_results": 0,
    }
    rates = metric_rates(counts)
    assert rates["answer_rate"] == 0.4
    assert rates["connection_rate"] == 0.7
    assert rates["technical_failure_rate"] == 0.2


def test_error_code_rate_and_share_use_different_denominators():
    values = error_rates({"503_CONGESTION": 5}, total_calls=100, technical_failures=10)
    assert values["503_CONGESTION"]["error_code_rate"] == 0.05
    assert values["503_CONGESTION"]["error_code_share"] == 0.5


def test_entity_observation_blocks_low_sample_and_imputed_buckets():
    rows = [{"result_code": "503_CONGESTION", "duration": 1, "employee_id": 1}]
    low = entity_observation("CARRIER", "VIETTEL", rows)
    assert low["sample_status"] == "INSUFFICIENT_SAMPLE"
    zero = entity_observation("CARRIER", "VNPT", [], is_imputed=True)
    assert zero["coverage_status"] == "INSUFFICIENT_COVERAGE"
    assert zero["candidate_status"] == "NOT_EVALUATED"
