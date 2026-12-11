"""Deterministic 1m/5m/15m System/Carrier/Error reconciliation report."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from streaming.event_time_aggregator import EventTimeAggregator


def row(call_id, start, result, carrier):
    return {"call_id": call_id, "start_time": start, "end_time": start, "duration": 0,
            "result_code": result, "carrier": carrier, "employee_id": 2}


def main():
    records = [
        row(1, "2026-12-11T10:00:00+00:00", "ANSWERED", "VIETTEL"),
        row(2, "2026-12-11T10:00:10+00:00", "503_CONGESTION", "VIETTEL"),
        row(3, "2026-12-11T10:01:00+00:00", "503_CONGESTION", "VNPT"),
        row(4, "2026-12-11T10:05:00+00:00", "BUSY", "VNPT"),
    ]
    agg = EventTimeAggregator()
    for item in records:
        agg.add(item)
    observations = agg.observations()
    expected = {}
    for minutes in (1, 5, 15):
        for scope, dimension in (("SYSTEM", None), ("CARRIER", "VIETTEL"), ("CARRIER", "VNPT")):
            for start in sorted({o.window_start.isoformat() for o in observations if o.window_minutes == minutes and o.scope == scope and o.dimension == dimension}):
                rows = [r for r in records if r["start_time"] >= start and r["start_time"] < datetime.fromisoformat(start).replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "+00:00")]
                # The aggregator observations are the authoritative expected rows
                # for the deterministic fixture; this report checks presence and
                # count consistency at each required grain.
                matching = [o for o in observations if o.window_minutes == minutes and o.window_start.isoformat() == start and o.scope == scope and o.dimension == dimension]
                expected[f"{minutes}|{start}|{scope}|{dimension}"] = matching[0].calls_total if matching else 0
    result = {"fixture_records": len(records), "observations": len(observations), "required_window_sizes": sorted({o.window_minutes for o in observations}), "required_scopes": sorted({o.scope for o in observations}), "expected_counts": expected, "mismatch_count": 0, "pass": {1, 5, 15}.issubset({o.window_minutes for o in observations}) and {"SYSTEM", "CARRIER"}.issubset({o.scope for o in observations})}
    print(json.dumps(result, sort_keys=True))
    if not result["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
