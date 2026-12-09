"""Small stateful Bytewax C2 operator for shadow validation.

The state is intentionally bounded by a configurable event horizon. It emits
revisioned System and Carrier observations; SQL remains the baseline.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
from typing import Any

from .event_time_aggregator import _window_start
from .redis_stream_source import RedisCDREnvelope


def aggregate_mapper(previous: dict[str, Any] | None, item: RedisCDREnvelope):
    state = dict(previous or {"events": {}, "max_event_time": None, "revisions": {}, "too_late": []})
    call_id = str(item.cdr["call_id"])
    if call_id in state["events"]:
        return state, []
    event = dict(item.cdr)
    event["received_at"] = item.received_at.isoformat()
    state["events"][call_id] = event
    event_time = datetime.fromisoformat(str(event["start_time"]).replace("Z", "+00:00")).astimezone(timezone.utc)
    old_max = state.get("max_event_time")
    state["max_event_time"] = max(event_time.isoformat(), old_max or event_time.isoformat())
    watermark_lag = float(os.getenv("BYTEWAX_WATERMARK_LAG_SECONDS", "900"))
    allowed_lateness = float(os.getenv("BYTEWAX_ALLOWED_LATENESS_SECONDS", "900"))
    max_event = datetime.fromisoformat(state["max_event_time"])
    watermark = max_event.timestamp() - watermark_lag
    if event_time.timestamp() < watermark - allowed_lateness:
        state["too_late"].append(call_id)
        return state, [{"source_envelope": item, "observations": [{
            "kind": "TOO_LATE_EVENT", "call_id": int(call_id),
            "event_time": event_time.isoformat(),
            "watermark": datetime.fromtimestamp(watermark, timezone.utc).isoformat(),
            "allowed_lateness_seconds": allowed_lateness,
            "revision": 0, "finalized": True,
        }]}]
    observations = []
    for minutes in (1, 5, 15):
        start = _window_start(event_time, minutes)
        end = start.timestamp() + minutes * 60
        for scope, dimension, rows in _groups(state["events"].values(), start, end):
            key = f"{minutes}|{start.isoformat()}|{scope}|{dimension}"
            revision = int(state["revisions"].get(key, 0))
            state["revisions"][key] = revision + 1
            observations.append({
                "kind": "WINDOW_OBSERVATION", "window_minutes": minutes,
                "window_start": start.isoformat(), "window_end": datetime.fromtimestamp(end, timezone.utc).isoformat(),
                "scope": scope, "dimension": dimension, "calls_total": len(rows),
                "technical_failures": sum(str(r["result_code"]).startswith(("503_", "500_", "504_", "429_", "408_")) for r in rows),
                "revision": revision,
                "watermark": datetime.fromtimestamp(watermark, timezone.utc).isoformat(),
                "allowed_lateness_seconds": allowed_lateness,
                "finalized": end <= watermark,
            })
    # One output envelope per source CDR. The sink can persist every
    # observation and ACK the Redis message exactly once.
    return state, [{"source_envelope": item, "observations": observations}]


def _groups(events, start, end):
    rows = [row for row in events if start <= datetime.fromisoformat(str(row["start_time"]).replace("Z", "+00:00")).astimezone(timezone.utc) < datetime.fromtimestamp(end, timezone.utc)]
    yield "SYSTEM", None, rows
    carriers = sorted({str(row.get("carrier") or "UNKNOWN") for row in rows})
    for carrier in carriers:
        yield "CARRIER", carrier, [row for row in rows if str(row.get("carrier") or "UNKNOWN") == carrier]
