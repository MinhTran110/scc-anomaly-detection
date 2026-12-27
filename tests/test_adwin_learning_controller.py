from anomaly_detection_python.adwin_drift import ADWINSignal, SIGNALS, evaluate_signals
from anomaly_detection_python.learning_controller import assess_drift


def test_adwin_tracks_only_declared_numeric_signals():
    assert set(SIGNALS) == {"technical_failure_rate", "connection_rate", "total_calls", "avg_duration_seconds"}
    detector = ADWINSignal(signal="technical_failure_rate", delta=0.05, min_subwindow=3)
    for value in [0.01] * 8:
        result = detector.update(value)
    assert result.status == "DRIFT_SIGNAL_ONLY"
    assert result.drift is False


def test_adwin_signal_and_learning_controller_do_not_predict_or_update():
    rows = [
        {
            "bucket_time": f"2027-03-01T09:{i:02d}:00+00:00",
            "technical_failure_rate": 0.01,
            "connection_rate": 0.9,
            "total_calls": 100,
            "avg_duration_seconds": 60,
        }
        for i in range(12)
    ]
    signals = evaluate_signals(rows, delta=0.05)
    decision = assess_drift(signals)
    assert all(row["mode"] == "DRIFT_SIGNAL_ONLY" for row in signals)
    assert decision["action"] in {"SUPPRESS_UPDATE", "OBSERVE", "RECOMMEND_REVIEW"}
    assert decision["model_update"] is False
    assert decision["threshold_update"] is False


def test_learning_controller_recommends_review_for_multiple_drift_signals():
    decision = assess_drift([{"bucket_time": "t", "signals": {"technical_failure_rate": {"drift": True}, "connection_rate": {"drift": True}}}])
    assert decision["action"] == "RECOMMEND_REVIEW"
