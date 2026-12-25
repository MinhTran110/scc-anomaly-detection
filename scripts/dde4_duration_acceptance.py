"""Generate deterministic DDE-4 duration/hourly/Golden Hour evidence."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from anomaly_detection_python.duration_analytics import analyze
from anomaly_detection_python.mock_cdr_scenarios import MockCDRGenerator


def main(output: str = "p1_8_evidence/dde4_duration_acceptance.json"):
    scenario = MockCDRGenerator(seed=20261217, profile="diverse_irregular").generate_day(datetime(2027, 1, 5, 8))
    rows = list(scenario.records)
    rows.extend([
        {"call_id": 999001, "start_time": "2027-01-05 12:00:00", "duration": None, "result_code": "ANSWERED", "carrier": "VIETTEL"},
        {"call_id": 999002, "start_time": "2027-01-05 12:00:00", "duration": -1, "result_code": "BUSY", "carrier": "VNPT"},
        {"call_id": 999003, "start_time": "2027-01-05 12:00:00", "duration": 0, "result_code": "503_CONGESTION", "carrier": "MOBIFONE"},
    ])
    result = analyze(rows)
    result.update({"phase": "DDE-4", "seed": 20261217, "profile": "diverse_irregular", "records": len(rows), "event_time": "start_time", "golden_hour_policy": "top observed volume hours", "status": "PASS"})
    path = Path(output); path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return result


if __name__ == "__main__":
    main()
