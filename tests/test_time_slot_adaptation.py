import numpy as np
import pandas as pd

from anomaly_detection_python.adwin_drift import ADWINSignal, TimeConditionedADWIN
from anomaly_detection_python.learning_controller import assess_slot_adaptation
from anomaly_detection_python.ml_train_pipeline import select_threshold_on_validation, split_train_val_test
from anomaly_detection_python.model_adaptation import (
    build_time_slot_candidate,
    evaluate_time_slot_candidate,
)
from scripts.ad5_time_slot_adaptation_eval import PARENT_HOUR_PROFILES, main as run_eval


def test_adwin_scale_aware_does_not_false_drift_on_normal_call_volume_jitter():
    detector = ADWINSignal(signal="total_calls", delta=0.05, min_subwindow=5)
    # Normal +/- 12 call jitter around 350 should NOT trigger concept drift.
    values = [350, 342, 358, 346, 360, 345, 355, 348, 352, 344, 359, 349, 354, 347]
    drifts = [detector.update(v).drift for v in values]
    assert not any(drifts)


def test_time_conditioned_adwin_ignores_diurnal_swings_and_localizes_shifted_hour():
    adwin = TimeConditionedADWIN(delta=0.05, min_subwindow=5)
    rows = []
    # 10 days: hour 10 stays ~350, hour 12 stays ~80 (diurnal difference),
    # hour 14 shifts cleanly from 200 -> 390 on days 5..9.
    for day in range(1, 11):
        for hour, base in ((10, 350), (12, 80), (14, 200 if day <= 5 else 390)):
            for q in (0, 15, 30, 45):
                rows.append({
                    "bucket_time": f"2027-03-{day:02d}T{hour:02d}:{q:02d}:00+00:00",
                    "hour": hour,
                    "total_calls": base + (q % 3),
                    "technical_failure_rate": 0.015,
                    "connection_rate": 0.72,
                    "avg_duration_seconds": 65.0,
                })
    adwin.evaluate_rows(rows)
    summary = adwin.slot_summary()
    assert summary["SYSTEM:SYSTEM:h10"]["has_drift"] is False
    assert summary["SYSTEM:SYSTEM:h12"]["has_drift"] is False
    assert summary["SYSTEM:SYSTEM:h14"]["has_drift"] is True


def test_time_conditioned_adwin_excludes_confirmed_anomalies():
    adwin = TimeConditionedADWIN(delta=0.05, min_subwindow=5)
    out = adwin.update_row({
        "bucket_time": "2027-03-01T12:15:00+00:00",
        "hour": 12,
        "total_calls": 500,
        "technical_failure_rate": 0.50,
        "connection_rate": 0.10,
        "avg_duration_seconds": 2.0,
        "confirmed_anomaly": True,
    })
    assert out["status"] == "EXCLUDED_CONFIRMED_ANOMALY"
    assert out["drifted_signals"] == []


def test_learning_controller_suppresses_unhealthy_regimes_and_short_bursts():
    drift_rows = [{"bucket_time": "2027-03-10T15:00:00+00:00", "day": "2027-03-10", "drifted_signals": ["total_calls"]}]
    # Unhealthy stuck-bot duration -> MUST suppress!
    unhealthy = [
        {
            "bucket_time": f"2027-03-{d:02d}T15:00:00+00:00",
            "technical_failure_rate": 0.02,
            "connection_rate": 0.30,
            "avg_duration_seconds": 3.0,
        }
        for d in range(10, 15)
    ]
    suppressed = assess_slot_adaptation(drift_rows, unhealthy, hour=15, min_sustained_days=3)
    assert suppressed["action"] == "SUPPRESS_UPDATE"
    assert suppressed["call_outcome_health"]["healthy"] is False
    assert suppressed["model_update"] is False

    # Healthy but only 1 day -> OBSERVE (too short to adapt)
    short_healthy = [
        {
            "bucket_time": "2027-03-10T14:00:00+00:00",
            "technical_failure_rate": 0.015,
            "connection_rate": 0.72,
            "avg_duration_seconds": 65.0,
        }
    ]
    observe = assess_slot_adaptation(drift_rows, short_healthy, hour=14, min_sustained_days=3)
    assert observe["action"] == "OBSERVE"


def test_chronological_train_val_test_split_and_validation_threshold():
    times = pd.date_range("2027-01-01 08:00:00", periods=50, freq="15min")
    df = pd.DataFrame({
        "bucket_time": times,
        "f1": np.linspace(0, 1, 50),
        "is_anomaly_gt": [1 if i in (5, 33, 45) else 0 for i in range(50)],
    })
    splits = split_train_val_test(df, ["f1"], train_ratio=0.60, val_ratio=0.20, exclude_train_anomalies=True)
    # Chronological separation with zero overlap and anomaly removed from Train.
    assert splits["train_df"]["bucket_time"].max() < splits["val_df"]["bucket_time"].min()
    assert splits["val_df"]["bucket_time"].max() < splits["test_df"]["bucket_time"].min()
    assert int(splits["y_train"].sum()) == 0

    choice = select_threshold_on_validation(
        scores=np.array([-0.30, -0.20, 0.05, 0.10, 0.15, 0.20]),
        labels=np.array([1, 1, 0, 0, 0, 0]),
        higher_is_anomaly=False,
        max_fpr=0.05,
    )
    assert choice["meets_fpr_budget"] is True
    assert choice["f1"] == 1.0


def test_end_to_end_time_slot_adaptation_eval(tmp_path):
    report = run_eval(str(tmp_path / "slot_eval.json"))
    decisions = report["controller_decisions"]
    assert decisions["h10"]["action"] == "SUPPRESS_UPDATE"
    assert decisions["h12"]["action"] == "SUPPRESS_UPDATE"
    assert decisions["h14"]["action"] == "RECOMMEND_REVIEW"
    assert decisions["h15"]["action"] == "SUPPRESS_UPDATE"
    assert decisions["h15"]["call_outcome_health"]["healthy"] is False

    ev = report["holdout_evaluation"]
    assert ev["adapted_hours"] == [14]
    assert set(ev["unchanged_hours"]) == {10, 12, 15}
    assert ev["untouched_hours_degraded"] is False
    assert ev["candidate"]["false_alarms_per_day"] < ev["current"]["false_alarms_per_day"]
    assert ev["candidate"]["f1"] > ev["current"]["f1"]
    assert ev["recommendation"] == "ACCEPT_CANDIDATE"
    assert ev["accepted"] is False
    assert ev["mode"] == "SHADOW_ONLY"
