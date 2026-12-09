from datetime import datetime, timedelta, timezone

from streaming.event_time_aggregator import EventTimeAggregator
from streaming.latency import latency_samples
from streaming.reconciliation import compare_observations, expected_observations

UTC = timezone.utc


def cdr(call_id, minute=0, result="ANSWERED", carrier="VIETTEL"):
    start = datetime(2026, 12, 9, 9, minute, tzinfo=UTC)
    return {"call_id": call_id, "start_time": start, "end_time": start + timedelta(seconds=10),
            "duration": 10, "result_code": result, "carrier": carrier, "employee_id": 2}


def test_reconciliation_is_zero_for_same_raw_fixture():
    records = [cdr(1, 0, "503_CONGESTION"), cdr(2, 1, "ANSWERED", "ORANGE")]
    expected = expected_observations(records)
    assert compare_observations(expected, expected) == []


def test_reconciliation_exposes_carrier_error_mismatch():
    records = [cdr(1, 0, "503_CONGESTION")]
    expected = expected_observations(records)
    actual = list(expected)
    item = actual[0]
    actual[0] = item.__class__(**{**item.__dict__, "technical_failures": 0})
    mismatches = compare_observations(expected, actual)
    assert any(item.field == "technical_failures" for item in mismatches)


def test_latency_reports_missing_and_real_delay():
    t0 = datetime(2026, 12, 9, tzinfo=UTC)
    result = latency_samples([
        {"event_time": t0, "received_at": t0 + timedelta(seconds=2), "processed_at": t0 + timedelta(seconds=3), "output_written_at": t0 + timedelta(seconds=4)},
        {"event_time": t0, "received_at": None, "processed_at": None, "output_written_at": None},
    ])
    assert result["receive_delay"]["p50"] == 2
    assert result["receive_delay"]["missing_count"] == 1
    assert result["end_to_end_latency"]["p50"] == 4
