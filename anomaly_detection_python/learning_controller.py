"""Shadow-only Learning Controller for ADWIN drift signals."""
from __future__ import annotations

from typing import Any, Iterable


def assess_drift(signals: Iterable[dict[str, Any]], *, min_drift_signals: int = 2) -> dict[str, Any]:
    """Recommend review; never retrain or change thresholds."""
    rows = list(signals)
    drifted = []
    for row in rows:
        for name, result in row.get("signals", {}).items():
            if result.get("drift") is True:
                drifted.append({"bucket_time": row.get("bucket_time"), "signal": name})
    if len(drifted) >= min_drift_signals:
        action = "RECOMMEND_REVIEW"
    elif drifted:
        action = "OBSERVE"
    else:
        action = "SUPPRESS_UPDATE"
    return {
        "action": action,
        "drift_events": drifted,
        "drift_event_count": len(drifted),
        "model_update": False,
        "threshold_update": False,
        "mode": "SHADOW_ONLY",
        "reason": "ADWIN signals require reviewed validation before any baseline/model change",
    }
