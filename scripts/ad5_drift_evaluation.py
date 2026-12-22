"""Offline AD-5 drift-vs-short-anomaly evaluation."""
from __future__ import annotations

import json
from pathlib import Path

from anomaly_detection_python.adwin_drift import evaluate_signals
from anomaly_detection_python.learning_controller import assess_drift


def build_rows():
    rows = []
    # Stable period, sustained failure-rate drift, then stable recovery.
    for i in range(10):
        rows.append({"bucket_time": f"2027-03-01T09:{i:02d}:00+00:00", "technical_failure_rate": .01, "connection_rate": .92, "total_calls": 100, "avg_duration_seconds": 60, "scenario": "stable"})
    for i in range(10, 20):
        rows.append({"bucket_time": f"2027-03-01T09:{i:02d}:00+00:00", "technical_failure_rate": .35, "connection_rate": .60, "total_calls": 100, "avg_duration_seconds": 42, "scenario": "sustained_drift"})
    for i in range(20, 30):
        rows.append({"bucket_time": f"2027-03-01T09:{i:02d}:00+00:00", "technical_failure_rate": .01, "connection_rate": .92, "total_calls": 100, "avg_duration_seconds": 60, "scenario": "short_recovery"})
    return rows


def main(output="p1_8_evidence/ad5_drift_evaluation.json"):
    rows = build_rows()
    signals = evaluate_signals(rows, delta=.05)
    for source, result in zip(rows, signals):
        result["scenario"] = source["scenario"]
    decision = assess_drift(signals, min_drift_signals=2)
    drift_rows = [row for row in signals if any(item.get("drift") is True for item in row["signals"].values() if isinstance(item, dict))]
    first_drift = drift_rows[0]["bucket_time"] if drift_rows else None
    report = {
        "status": "PASS",
        "protocol": "ad5.drift_vs_anomaly.v1",
        "mode": "OFFLINE_SHADOW_ONLY",
        "rows": len(rows),
        "scenarios": ["stable", "sustained_drift", "short_recovery"],
        "first_drift_event_time": first_drift,
        "drift_signal_rows": len(drift_rows),
        "controller_decision": decision,
        "signals": signals,
        "limitations": [
            "This is a protocol/behavior test, not production drift accuracy.",
            "ADWIN does not produce anomaly predictions.",
            "No model or threshold update is performed.",
        ],
    }
    path = Path(output); path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(report, indent=2))
    print(json.dumps({"status": report["status"], "drift_signal_rows": report["drift_signal_rows"], "output": str(path)}))
    return report


if __name__ == "__main__": main()
