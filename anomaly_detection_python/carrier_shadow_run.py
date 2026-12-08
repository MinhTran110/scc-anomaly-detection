"""Read-only carrier shadow evaluation for P1.4.

No alert, Telegram, incident or database write is performed by this module.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

try:
    from canonical_metrics import normalize_carrier
    from entity_detection import apply_carrier_baseline, carrier_shadow_observation, persistent_candidates
except ImportError:
    from anomaly_detection_python.canonical_metrics import normalize_carrier
    from anomaly_detection_python.entity_detection import (
        apply_carrier_baseline, carrier_shadow_observation, persistent_candidates,
    )


def carrier_baseline(records: list[dict[str, Any]]) -> dict[tuple[str, int, int], float]:
    """Build a simple descriptive baseline by carrier/hour/weekday."""
    totals: dict[tuple[str, int, int], list[int]] = defaultdict(lambda: [0, 0])
    for row in records:
        start = row.get("start_time")
        if isinstance(start, str):
            start = datetime.fromisoformat(start.replace("Z", "+00:00"))
        if not isinstance(start, datetime):
            continue
        key = (normalize_carrier(row.get("carrier")), start.hour, start.weekday())
        totals[key][0] += 1
        if row.get("result_code") in {"503_CONGESTION", "500_SERVER_ERROR", "504_GATEWAY_TIMEOUT", "429_TOO_MANY_REQUESTS", "408_REQUEST_TIMEOUT"}:
            totals[key][1] += 1
    return {key: failures / total for key, (total, failures) in totals.items() if total > 0}


def run_shadow(records: list[dict[str, Any]], min_volume: int = 20, min_failures: int = 5) -> list[dict[str, Any]]:
    """Evaluate all carrier/bucket observations in memory."""
    grouped: dict[tuple[Any, str], list[dict[str, Any]]] = defaultdict(list)
    for row in records:
        start = row.get("start_time")
        if isinstance(start, str):
            start = datetime.fromisoformat(start.replace("Z", "+00:00"))
        if not isinstance(start, datetime):
            continue
        bucket = start.replace(minute=(start.minute // 15) * 15, second=0, microsecond=0)
        grouped[(bucket, normalize_carrier(row.get("carrier")))].append(row)
    baseline = carrier_baseline(records)
    observations = []
    for (bucket, carrier), rows in sorted(grouped.items(), key=lambda item: (item[0][0], item[0][1])):
        observation = carrier_shadow_observation(
            rows, carrier, bucket_time=bucket,
            min_volume=min_volume, min_failures=min_failures,
        )
        baseline_rate = baseline.get((carrier, bucket.hour, bucket.weekday()))
        observations.append(apply_carrier_baseline(observation, baseline_rate, margin=0.05))
    return persistent_candidates(observations, required=2)
