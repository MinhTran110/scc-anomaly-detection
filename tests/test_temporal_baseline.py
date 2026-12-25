from anomaly_detection_python.temporal_baseline import build_temporal_baseline, update_baseline


def row(ts, result="ANSWERED", **extra):
    return {"start_time": ts, "result_code": result, **extra}


def test_baseline_uses_event_time_hour_and_weekday_with_volume_and_failure_rate():
    rows = []
    for day in ("2027-01-04", "2027-01-11", "2027-01-18"):
        rows += [row(f"{day}T09:01:00+00:00") for _ in range(9)]
        rows += [row(f"{day}T09:02:00+00:00", "503_CONGESTION")]
    baseline = build_temporal_baseline(rows, min_samples=3)
    hour = baseline["hour_of_day"]["9"]
    weekday = baseline["day_of_week"]["0"]
    assert hour["volume"]["mean"] == 10
    assert hour["failure_rate"]["mean"] == 0.1
    assert weekday["volume"]["sample_count"] == 3
    assert baseline["event_time_field"] == "start_time"


def test_insufficient_sample_and_confirmed_anomaly_are_not_learned():
    rows = [row("2027-01-04T14:00:00+00:00", "503_CONGESTION", label_status="CONFIRMED")]
    baseline = build_temporal_baseline(rows, min_samples=1)
    assert baseline["observations"] == []
    assert baseline["hour_of_day"] == {}

    small = build_temporal_baseline([row("2027-01-05T23:00:00+00:00")], min_samples=2)
    assert small["hour_of_day"]["23"]["volume"]["status"] == "INSUFFICIENT_SAMPLE"


def test_rebuild_is_deterministic_and_update_does_not_mutate_existing():
    rows = [row("2027-01-04T10:00:00+00:00") for _ in range(3)]
    first = build_temporal_baseline(rows, min_samples=1)
    second = update_baseline(first, [], min_samples=1)
    assert first == second
    assert first["observations"] is not second["observations"]
