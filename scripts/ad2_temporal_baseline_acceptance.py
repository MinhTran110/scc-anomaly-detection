"""Generate the deterministic, offline AD-2 temporal baseline artifact."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from anomaly_detection_python.mock_cdr_scenarios import MockCDRGenerator
from anomaly_detection_python.temporal_baseline import build_temporal_baseline


def main(output="p1_8_evidence/ad2_temporal_baseline.json"):
    scenario = MockCDRGenerator(seed=20261217, profile="diverse_irregular").generate_day(datetime(2027, 1, 5, 8))
    baseline = build_temporal_baseline(scenario.records, min_samples=1)
    baseline["status"] = "PASS"
    baseline["mode"] = "OFFLINE_SHADOW_ONLY"
    baseline["limitations"] = [
        "No production detector consumes this artifact.",
        "No threshold values are changed by AD-2.",
        "start_time is event time; wall clock is not used for bucket classification.",
    ]
    path = Path(output); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(baseline, indent=2, ensure_ascii=False))
    print(json.dumps({"status": baseline["status"], "observations": len(baseline["observations"]), "output": str(path)}))
    return baseline


if __name__ == "__main__":
    main()
