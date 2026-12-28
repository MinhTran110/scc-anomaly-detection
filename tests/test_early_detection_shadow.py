"""Unit tests for live 1m/5m/15m Early Shadow Detection + AD2 Dynamic + HST Shadow."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from anomaly_detection_python.early_detection_shadow import (
    evaluate_carrier_ad2_dynamic,
    evaluate_early_windows,
    evaluate_live_ad2_and_hst,
)
from anomaly_detection_python.ml_inference_engine import (
    ML_SERVING_FEATURE_COLUMNS,
    SCCAnomalyInferenceEngine,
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


def test_hst_does_not_false_positive_across_diurnal_hours():
    """Regression test for Bug #1: HST must NOT flag healthy afternoon hours as anomalies."""
    hour_profile = {8: 150, 9: 300, 10: 320, 11: 240, 12: 95, 13: 180, 14: 260, 15: 250, 16: 200, 17: 110}
    buckets = []
    start = datetime(2026, 12, 21, 8, 0, 0, tzinfo=timezone.utc)
    for day in range(4):
        for h, vol in hour_profile.items():
            for q in (0, 15, 30, 45):
                if h == 17 and q >= 30:
                    continue
                bt = start + timedelta(days=day, hours=h - 8, minutes=q)
                v = vol + ((day + q) % 5) * 4
                f = max(1, int(v * 0.02))
                buckets.append({
                    "bucket_time": bt,
                    "calls_total": v,
                    "calls_connected": int(v * 0.58),
                    "calls_failed": f,
                    "avg_duration": 66.0,
                    "is_imputed": False,
                })

    res = evaluate_live_ad2_and_hst(buckets)
    # Zero false positives across 152 completely normal buckets spanning morning/lunch/afternoon!
    assert len(res["hst_alerts"]) == 0, f"Unexpected HST false positives: {res['hst_alerts'][:3]}"

    # Now append a genuine SIP outage at 14:30 on Day 4 and confirm HST catches it
    buckets.append({
        "bucket_time": start + timedelta(days=4, hours=6, minutes=30),
        "calls_total": 310,
        "calls_connected": 70,
        "calls_failed": 145,
        "avg_duration": 18.0,
        "is_imputed": False,
    })
    res_with_outage = evaluate_live_ad2_and_hst(buckets)
    assert len(res_with_outage["hst_alerts"]) >= 1
    assert res_with_outage["hst_state"]["state"] == "CONFIRMED_SHADOW"


def test_ad2_dynamic_detects_single_carrier_outage_masked_globally():
    """Regression test for Bug #3: AD2_DYNAMIC must isolate carrier-level outages."""
    base = datetime(2026, 12, 20, 14, 0, 0, tzinfo=timezone.utc)
    carrier_rows = []
    for day in range(5):
        bt = base + timedelta(days=day)
        carrier_rows.extend([
            {"bucket_time": bt, "carrier": "VIETTEL", "calls_total": 200, "calls_failed": 4},
            {"bucket_time": bt, "carrier": "VNPT", "calls_total": 120, "calls_failed": 2},
            {"bucket_time": bt, "carrier": "MOBIFONE", "calls_total": 80, "calls_failed": 2},
        ])
    # Day 5: MOBIFONE suffers 40% SIP trunk failure while VIETTEL & VNPT stay healthy
    bt_out = base + timedelta(days=5)
    carrier_rows.extend([
        {"bucket_time": bt_out, "carrier": "VIETTEL", "calls_total": 205, "calls_failed": 4},
        {"bucket_time": bt_out, "carrier": "VNPT", "calls_total": 118, "calls_failed": 2},
        {"bucket_time": bt_out, "carrier": "MOBIFONE", "calls_total": 80, "calls_failed": 32},
    ])

    res = evaluate_carrier_ad2_dynamic(carrier_rows)
    mob_alerts = [a for a in res["carrier_ad2_alerts"] if a["entity_type"] == "CARRIER" and a["entity_id"] == "MOBIFONE"]
    assert len(mob_alerts) == 1
    assert "MOBIFONE" in mob_alerts[0]["error_signature"]
    assert len(res["carrier_ad2_states"]) == 3


def test_ml_inference_engine_validates_11_feature_contract_and_separates_if_only():
    """Regression test for Bug #2: Verify 11-feature serving contract & ML_IF_ONLY separation."""
    engine = SCCAnomalyInferenceEngine()
    assert engine.is_ready is True
    assert engine.contract_status["status"] == "READY"
    assert engine.contract_status["serving_features"] == len(ML_SERVING_FEATURE_COLUMNS) == 11
    assert engine.contract_status["model_features"] == 11
    assert engine.contract_status["scaler_features"] == 11

    normal = engine.predict_bucket(
        calls_total=220, calls_failed=4, avg_duration=68.0, hour=10, dayofweek=1,
        calls_total_lag1=215, rolling_mean_4=218.0, rolling_std_4=8.0,
    )
    assert normal["is_anomaly"] is False
    assert normal["ml_if_only_anomaly"] is False
    assert normal["rule_override_anomaly"] is False
    assert normal["feature_contract"] == "READY"

    outage = engine.predict_bucket(
        calls_total=300, calls_failed=180, avg_duration=8.0, hour=14, dayofweek=1,
        calls_total_lag1=220, rolling_mean_4=240.0, rolling_std_4=40.0,
        failed_carrier="VIETTEL", specific_error="503_CONGESTION",
    )
    assert outage["is_anomaly"] is True
    assert outage["ml_if_only_anomaly"] is True
    assert outage["rule_override_anomaly"] is True
    assert outage["severity"] == "CRITICAL"
