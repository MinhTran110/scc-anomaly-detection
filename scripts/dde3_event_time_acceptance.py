"""Deterministic DDE-3 event-time/window acceptance report."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from streaming.event_time_aggregator import EventTimeAggregator
from streaming.reconciliation import compare_observations, expected_observations


UTC = timezone.utc


def cdr(call_id: int, minute: int, *, result: str = "ANSWERED", carrier: str = "VIETTEL"):
    start = datetime(2027, 1, 6, 10, minute, tzinfo=UTC)
    return {
        "call_id": call_id,
        "start_time": start,
        "end_time": start + timedelta(seconds=10),
        "duration": 10,
        "result_code": result,
        "carrier": carrier,
        "employee_id": 1,
    }


def main(output: str = "p1_8_evidence/dde3_event_time_acceptance.json"):
    # Progresses watermark, exercises a valid late event, duplicate/conflict,
    # too-late classification, and all required public grains.
    records = [
        cdr(1, 0, result="503_CONGESTION", carrier="VIETTEL"),
        cdr(2, 1, carrier="VNPT"),
        cdr(3, 16, carrier="MOBIFONE"),
        cdr(4, 31, carrier="VIETTEL"),
    ]
    agg = EventTimeAggregator(allowed_lateness=timedelta(minutes=5))
    accepted = [agg.add(row) for row in records]
    duplicate = agg.add(cdr(2, 1, carrier="VNPT"))
    conflict = agg.add(cdr(2, 1, result="BUSY", carrier="VNPT"))
    too_late = agg.add(cdr(5, 0, result="ANSWERED", carrier="MOBIFONE"))
    observations = agg.observations()
    expected = expected_observations(records)
    mismatches = compare_observations(expected, observations)
    grains = {minutes: sum(row.window_minutes == minutes for row in observations) for minutes in (1, 5, 15)}
    scopes = sorted({row.scope for row in observations})
    finalized = sum(row.finalized for row in observations)
    report = {
        "phase": "DDE-3",
        "event_time": "start_time",
        "window_semantics": "UTC half-open event-time windows",
        "accepted_statuses": accepted,
        "duplicate_status": duplicate,
        "conflict_status": conflict,
        "too_late_status": too_late,
        "watermark": agg.watermark.isoformat() if agg.watermark else None,
        "allowed_lateness_seconds": agg.allowed_lateness.total_seconds(),
        "observation_counts_by_window": grains,
        "scopes": scopes,
        "finalized_observations": finalized,
        "reconciliation_mismatches": len(mismatches),
        "status": "PASS" if duplicate == "DUPLICATE" and conflict == "CONFLICT" and too_late == "TOO_LATE" and not mismatches and all(grains.values()) else "FAIL",
        "limitations": [
            "This deterministic fixture validates event-time semantics, not production latency or detection accuracy.",
            "Campaign runtime is intentionally out of scope for DDE-3.",
            "SQL remains the temporary validation baseline.",
        ],
    }
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    main()
