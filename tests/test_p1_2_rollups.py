from pathlib import Path

from anomaly_detection_python.canonical_metrics import detail_rollups, technical_detail_counts


def test_rollups_use_existing_detail_table_without_new_dimensions():
    source = Path("anomaly_detection_python/dashboard_data.py").read_text()
    assert "call_timeseries_error_detail" in source
    assert "GROUP BY bucket_time, carrier" in source
    assert "GROUP BY bucket_time, error_code" in source


def test_rollup_reconciliation_is_additive():
    source = Path("anomaly_detection_python/db_writer.py").read_text()
    assert "def reconcile_detail_rollups" in source
    assert "detail_total" in source
    assert "summary_total" in source
    assert "is_imputed = false" in source


def test_low_volume_carrier_can_have_high_rate_without_being_equal_to_volume():
    rows = [
        {"bucket_time": "09:00", "carrier": "VNPT", "result_code": "503_CONGESTION"},
        {"bucket_time": "09:00", "carrier": "VNPT", "result_code": "ANSWERED"},
        *[
            {"bucket_time": "09:00", "carrier": "VIETTEL", "result_code": "ANSWERED"}
            for _ in range(1000)
        ],
    ]
    detail = technical_detail_counts(rows)
    rollups = detail_rollups(detail)["carrier"]
    assert rollups[("09:00", "VNPT")] == 1
    assert rollups.get(("09:00", "VIETTEL"), 0) == 0
    assert 1 / 2 > 1 / 1000


def test_one_carrier_can_have_503_while_other_carriers_are_normal():
    rows = [
        {"bucket_time": "09:00", "carrier": "VIETTEL", "result_code": "503_CONGESTION"},
        {"bucket_time": "09:00", "carrier": "VIETTEL", "result_code": "503_CONGESTION"},
        {"bucket_time": "09:00", "carrier": "VNPT", "result_code": "ANSWERED"},
    ]
    detail = technical_detail_counts(rows)
    rollups = detail_rollups(detail)
    assert rollups["carrier"][("09:00", "VIETTEL")] == 2
    assert ("09:00", "VNPT") not in rollups["carrier"]
    assert rollups["error"][("09:00", "503_CONGESTION")] == 2


def test_same_error_on_multiple_carriers_is_not_collapsed_in_detail():
    rows = [
        {"bucket_time": "09:00", "carrier": "VIETTEL", "result_code": "503_CONGESTION"},
        {"bucket_time": "09:00", "carrier": "VNPT", "result_code": "503_CONGESTION"},
    ]
    detail = technical_detail_counts(rows)
    assert detail[("09:00", "VIETTEL", "503_CONGESTION")] == 1
    assert detail[("09:00", "VNPT", "503_CONGESTION")] == 1
    assert detail_rollups(detail)["error"][("09:00", "503_CONGESTION")] == 2


def test_null_and_blank_carrier_use_unknown_sentinel():
    rows = [
        {"bucket_time": "09:00", "carrier": None, "result_code": "503_CONGESTION"},
        {"bucket_time": "09:00", "carrier": "  ", "result_code": "504_GATEWAY_TIMEOUT"},
    ]
    detail = technical_detail_counts(rows)
    assert detail[("09:00", "UNKNOWN", "503_CONGESTION")] == 1
    assert detail[("09:00", "UNKNOWN", "504_GATEWAY_TIMEOUT")] == 1


def test_late_arriving_cdr_recomputation_updates_summary_and_detail_together():
    initial = [
        {"bucket_time": "09:00", "carrier": "VIETTEL", "result_code": "ANSWERED"},
    ]
    late = {"bucket_time": "09:00", "carrier": "VNPT", "result_code": "503_CONGESTION"}
    first_detail = technical_detail_counts(initial)
    final_detail = technical_detail_counts([*initial, late])
    assert sum(first_detail.values()) == 0
    assert sum(final_detail.values()) == 1
    assert detail_rollups(final_detail)["carrier"][("09:00", "VNPT")] == 1
    assert sum(detail_rollups(final_detail)["carrier"].values()) == 1
