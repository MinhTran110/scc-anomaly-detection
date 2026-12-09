from datetime import datetime, timezone

import pytest

from anomaly_detection_python.p1_5_streaming_contract import (
    deduplicate_replay,
    event_time,
    latency_summary,
    receive_delay_seconds,
    window_start,
)

UTC = timezone.utc


def cdr(call_id=1, result_code="ANSWERED"):
    return {
        "call_id": call_id,
        "start_time": "2026-12-02T09:01:10+00:00",
        "end_time": "2026-12-02T09:01:20+00:00",
        "duration": 10,
        "result_code": result_code,
        "carrier": "VIETTEL",
        "employee_id": 2,
    }


def test_event_time_and_tumbling_boundaries_are_utc():
    item = cdr()
    assert event_time(item).tzinfo == UTC
    assert window_start(event_time(item), 1) == datetime(2026, 12, 2, 9, 1, tzinfo=UTC)
    assert window_start(event_time(item), 15) == datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


def test_receive_delay_is_measured_from_start_time():
    assert receive_delay_seconds(cdr(), "2026-12-02T09:01:25+00:00") == 15


def test_latency_summary_exposes_missing_and_negative_values():
    assert latency_summary([])["p50"] is None
    summary = latency_summary([-1, 1, 2, 3, 4])
    assert summary["count"] == 5
    assert summary["negative_count"] == 1


def test_replay_dedupes_same_call_id_and_exposes_conflict():
    accepted, conflicts = deduplicate_replay([cdr(), cdr(), cdr(result_code="503_CONGESTION")])
    assert len(accepted) == 1
    assert len(conflicts) == 1


def test_invalid_window_is_rejected():
    with pytest.raises(ValueError):
        window_start(datetime.now(UTC), 2)
