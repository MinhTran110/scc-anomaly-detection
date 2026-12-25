"""Read-only audit/reconciliation for Phase DDE-1 multidimensional fixtures."""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime, time
from pathlib import Path

from anomaly_detection_python.mock_cdr_scenarios import MockCDRGenerator
from anomaly_detection_python.result_mapping import TECHNICAL_FAILURE_RESULTS


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="p1_8_evidence/dde1_multidimensional_audit.json")
    parser.add_argument("--seed", type=int, default=20261217)
    args = parser.parse_args()

    day = datetime(2027, 1, 5, 8, 0)
    reports = []
    for profile in ("diverse_irregular", "replay_edge_cases"):
        scenario = MockCDRGenerator(seed=args.seed, profile=profile).generate_day(day)
        records = scenario.records
        by_bucket = defaultdict(list)
        for row in records:
            by_bucket[row["start_time"][:16]].append(row)
        carrier = Counter(row["carrier"] for row in records)
        campaigns = Counter(row["campaign_id"] for row in records)
        errors = Counter(row["result_code"] for row in records if row["result_code"] in TECHNICAL_FAILURE_RESULTS)
        labels = Counter(scenario.labels.values())
        durations = [row["duration"] for row in records]
        golden = [row for row in records if 9 <= datetime.fromisoformat(row["start_time"]).hour < 11]
        raw_technical = sum(row["result_code"] in TECHNICAL_FAILURE_RESULTS for row in records)
        grouped_technical = sum(
            sum(row["result_code"] in TECHNICAL_FAILURE_RESULTS for row in rows)
            for rows in by_bucket.values()
        )
        reports.append({
            "profile": profile,
            "metadata": scenario.metadata,
            "records": len(records),
            "carriers": dict(carrier),
            "campaigns": dict(campaigns),
            "error_codes": dict(errors),
            "labels": dict(labels),
            "duration": {"min": min(durations), "max": max(durations), "distinct": len(set(durations))},
            "golden_hour_records_09_11": len(golden),
            "delivery_kinds": dict(Counter(event["kind"] for event in scenario.delivery_events)),
            "reconciliation": {
                "raw_records": len(records),
                "bucketed_records": sum(len(rows) for rows in by_bucket.values()),
                "technical_failures_raw": raw_technical,
                "technical_failures_bucketed": grouped_technical,
                "status": "PASS" if len(records) == sum(len(rows) for rows in by_bucket.values()) and raw_technical == grouped_technical else "FAIL",
            },
        })

    report = {
        "phase": "DDE-1",
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "seed": args.seed,
        "event_time": "start_time",
        "window_semantics": "half-open event-time buckets; fixture audit uses 15-minute grouping",
        "profiles": reports,
        "status": "PASS" if all(item["reconciliation"]["status"] == "PASS" for item in reports) else "FAIL",
        "limitations": [
            "Fixture reconciliation is not a production accuracy claim.",
            "Live producer/runtime and production alerting require a separate read-only runtime audit.",
        ],
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
