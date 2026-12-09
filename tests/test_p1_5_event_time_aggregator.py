from datetime import datetime, timedelta

from streaming.event_time_aggregator import EventTimeAggregator


def cdr(call_id, start="2026-12-09T09:00:10+00:00", result="ANSWERED", carrier="VIETTEL"):
    end = (datetime.fromisoformat(start) + timedelta(seconds=10)).isoformat()
    return {"call_id": call_id, "start_time": start, "end_time": end,
            "duration": 10, "result_code": result, "carrier": carrier, "employee_id": 2}


def find(rows, minutes, scope, dimension):
    return next(row for row in rows if row.window_minutes == minutes and row.scope == scope and row.dimension == dimension)


def test_duplicate_is_counted_once_and_conflict_is_exposed():
    agg = EventTimeAggregator()
    assert agg.add(cdr(1)) == "ACCEPTED"
    assert agg.add(cdr(1)) == "DUPLICATE"
    assert agg.add(cdr(1, result="503_CONGESTION")) == "CONFLICT"
    assert len(agg.observations()) == 6
    assert find(agg.observations(), 1, "SYSTEM", None).calls_total == 1
    assert len(agg.conflicts) == 1


def test_system_carrier_and_error_windows_use_same_event_time():
    agg = EventTimeAggregator()
    agg.add(cdr(1, result="503_CONGESTION", carrier="VIETTEL"))
    agg.add(cdr(2, result="ANSWERED", carrier="ORANGE"))
    rows = agg.observations()
    assert find(rows, 5, "SYSTEM", None).calls_total == 2
    assert find(rows, 5, "CARRIER", "VIETTEL").technical_failures == 1
    assert find(rows, 5, "ERROR_CODE", "503_CONGESTION").calls_total == 1
    assert find(rows, 5, "CARRIER_ERROR", "VIETTEL|503_CONGESTION").calls_total == 1


def test_too_late_event_is_not_silently_accepted():
    agg = EventTimeAggregator(allowed_lateness=timedelta(minutes=5))
    agg.add(cdr(1, "2026-12-09T10:05:00+00:00"))
    agg.add(cdr(2, "2026-12-09T10:10:00+00:00"))
    assert agg.add(cdr(3, "2026-12-09T09:00:00+00:00")) == "TOO_LATE"
    assert len(agg.too_late) == 1


def test_late_event_within_allowed_lateness_updates_window_revision():
    agg = EventTimeAggregator(allowed_lateness=timedelta(minutes=15))
    agg.add(cdr(1, "2026-12-09T10:00:00+00:00"))
    first = find(agg.observations(), 15, "SYSTEM", None)
    agg.add(cdr(2, "2026-12-09T10:00:00+00:00"))
    second = find(agg.observations(), 15, "SYSTEM", None)
    assert second.calls_total == first.calls_total + 1
    assert second.revision > first.revision
