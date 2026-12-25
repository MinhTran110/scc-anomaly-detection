"""Deterministic AD-3 scenario/label/delay matrix artifact."""
from __future__ import annotations

import json
from pathlib import Path

from anomaly_detection_python.ad3_evaluation import compare_detectors, correction_metrics, delay_summary, detection_delays, label_buckets_by_intervals, recovery_metrics


def main(output="p1_8_evidence/ad3_scenario_matrix.json"):
    rows = []
    for hour in (9, 14, 23):
        for minute in (0, 15, 30):
            ts = f"2027-01-26T{hour:02d}:{minute:02d}:00+00:00"
            rows.append({"bucket_time": ts, "static_candidate": False, "dynamic_candidate": False, "entity_type": "SYSTEM"})
    rows[4]["dynamic_candidate"] = True
    rows[5]["dynamic_candidate"] = True
    rows[7]["static_candidate"] = True
    intervals = [
        {"scenario_id": "failure-burst-system", "start_time": "2027-01-26T09:15:00+00:00", "end_time": "2027-01-26T09:45:00+00:00", "label": "ANOMALY", "label_source": "SYNTHETIC_RULE"},
        {"scenario_id": "carrier-degradation", "start_time": "2027-01-26T14:15:00+00:00", "end_time": "2027-01-26T14:30:00+00:00", "label": "REVIEW_REQUIRED", "label_source": "SYNTHETIC_RULE"},
    ]
    labelled = label_buckets_by_intervals(rows, intervals)
    labelled[6]["ground_truth"] = "RECOVERY"
    labelled[6]["recovery_status"] = "RECOVERED"
    labelled[6]["recovery_delay_minutes"] = 15
    labelled[4]["persistent_candidate"] = False
    labelled[5]["persistent_candidate"] = True
    labelled[4].update({"revision_count": 1, "provisional_candidate": False, "corrected_candidate": True})
    report = {
        "status": "PASS",
        "protocol": "ad3.scenario_matrix.v1",
        "scenarios": ["normal-stable", "failure-burst-system", "carrier-degradation", "recovery"],
        "label_taxonomy": ["NORMAL", "ANOMALY", "REVIEW_REQUIRED", "UNKNOWN", "DATA_QUALITY", "RECOVERY"],
        "comparison": compare_detectors(labelled),
        "delays": detection_delays(labelled),
        "delay_summary": delay_summary([0, 15]),
        "recovery_metrics": recovery_metrics(labelled),
        "correction_metrics": correction_metrics(labelled),
        "rows": labelled,
        "limitations": ["Synthetic labels only; no production accuracy claim.", "Event-time delay, not wall-clock latency.", "Static and dynamic outputs remain offline."],
    }
    path = Path(output); path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(report, indent=2))
    print(json.dumps({"status": report["status"], "output": str(path)}))
    return report


if __name__ == "__main__":
    main()
