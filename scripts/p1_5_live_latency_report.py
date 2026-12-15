"""Compute p50/p95/p99 latency evidence from Bytewax JSONL output."""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path


def percentile(values, p):
    values = sorted(values)
    if not values: return None
    return values[min(len(values) - 1, int((len(values) - 1) * p))]


def main(path):
    rows = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    receive = []
    for row in rows:
        value = row.get("receive_delay_seconds", row.get("arrival_lag_seconds"))
        if value is not None:
            receive.append(float(value))
    result = {
        "rows": len(rows),
        "receive_delay": {"count": len(receive), "p50": percentile(receive, .50), "p95": percentile(receive, .95), "p99": percentile(receive, .99), "max": max(receive) if receive else None},
        "missing_receive_delay": sum(r.get("receive_delay_seconds", r.get("arrival_lag_seconds")) is None for r in rows),
        "negative_receive_delay": sum(v < 0 for v in receive),
    }
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main(sys.argv[1])
