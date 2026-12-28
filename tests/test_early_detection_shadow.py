"""Unit tests for live 1m/5m/15m Early Shadow Detection + AD2 Dynamic + HST Shadow."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from anomaly_detection_python.early_detection_shadow import (
    evaluate_early_windows,
    evaluate_live_ad2_and_hst,
)


def test_early_1m_5m_15m_detects_sip_burst_within_one_minute():
    base = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)
    cdrs = []
    # Minute 0: normal traffic (20 calls, 0 errors)
    for i in range(20):
        st = base + timedelta(seconds=i * 2)
        cdrs.append({
            "call_id": 1000 + i,
            "start_time": st,
            "end_time": st + timedelta(seconds=60),
            "duration": 60,
            "result_code": "ANSWERED",
            "carrier": "VIETTEL",
            "employee_id": 2,
        })
    # Minute 1: sudden VIETTEL 503 outage (12 failed out of 15 calls in 60s!)
    for i in range(15):
        st = base + timedelta(minutes=1, seconds=i * 3)
        is_err = i < 12
        cdrs.append({
            "call_id": 2000 + i,
            "start_time": st,
            "end_time": st + timedelta(seconds=2 if is_err else 55),
            "duration": 2 if is_err else 55,
            "result_code": "503_CONGESTION" if is_err else "ANSWERED",
            "carrier": "VIETTEL",
            "employee_id": 2,
        })

    res = evaluate_early_windows(cdrs)
    assert res["accepted_cdrs"] == 35
    assert res["window_counts"][1] >= 2
    assert res["window_counts"][5] >= 1
    assert res["window_counts"][15] >= 1
    early_1m = [a for a in res["shadow_alerts"] if a["window_minutes"] == 1 and a["entity_id"] == "VIETTEL"]
    assert len(early_1m) >= 1
    assert "503_CONGESTION" in early_1m[0]["error_signature"]


def test_live_ad2_and_hst_shadow_produce_real_detections_on_anomalous_bucket():
    base = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
    buckets = []
    # 10 normal buckets at hour 10
    for day in range(10):
        buckets.append({
            "bucket_time": base + timedelta(days=day),
            "calls_total": 200 + (day % 3) * 5,
            "calls_connected": 130,
            "calls_failed": 4,
            "avg_duration": 72.0,
            "is_imputed": False,
        })
    # Day 10: massive 503 failure + surge
    buckets.append({
        "bucket_time": base + timedelta(days=10),
        "calls_total": 720,
        "calls_connected": 110,
        "calls_failed": 260,
        "avg_duration": 14.0,
        "is_imputed": False,
    })

    res = evaluate_live_ad2_and_hst(buckets)
    assert len(res["ad2_alerts"]) >= 1
    assert len(res["hst_alerts"]) >= 1
    assert res["ad2_state"]["state"] == "CONFIRMED_SHADOW"
    assert res["hst_state"]["state"] == "CONFIRMED_SHADOW"
