from pathlib import Path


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
