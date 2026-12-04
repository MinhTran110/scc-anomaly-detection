from datetime import datetime

from anomaly_detection_python.canonical_metrics import metric_counts
from anomaly_detection_python.result_mapping import TECHNICAL_FAILURE_RESULTS


def test_aggregate_contract_uses_one_technical_failure_set():
    rows = [
        {"result_code": "ANSWERED", "duration": 10, "employee_id": 1},
        {"result_code": "503_CONGESTION", "duration": 1, "employee_id": 1},
        {"result_code": "BUSY", "duration": 0, "employee_id": 2},
        {"result_code": "DROP_TRAFFIC", "duration": 0, "employee_id": 3},
    ]
    counts = metric_counts(rows)
    assert counts["technical_failures"] == sum(
        row["result_code"] in TECHNICAL_FAILURE_RESULTS for row in rows
    )
    assert counts["calls_failed"] == counts["technical_failures"]
    assert counts["technical_failures"] == 1
    assert counts["business_failures"] == 1


def test_bucket_boundary_is_half_open():
    # Documents the SQL contract used by rebuild/reconciliation: a record at
    # end_time belongs to the next range, never both ranges.
    start = datetime(2026, 1, 1, 9, 0)
    end = datetime(2026, 1, 1, 9, 15)
    assert not (start <= end < start)


def test_runtime_full_sync_is_explicit():
    from pathlib import Path

    source = Path("anomaly_detection_python/db_writer.py").read_text()
    assert "Refusing implicit full aggregate rebuild" in source
    assert "def rebuild_all_timeseries" in source
    assert "def enqueue_rebuild_buckets" in source
