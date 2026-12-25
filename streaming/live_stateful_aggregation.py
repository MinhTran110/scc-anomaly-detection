"""Small stateful Bytewax C2 operator for shadow validation.

The state is intentionally bounded by a configurable event horizon. It emits
revisioned System and Carrier observations; SQL remains the baseline.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from typing import Any

from .event_time_aggregator import _window_start
from .redis_stream_source import RedisCDREnvelope
from .retention import cleanup_aggregation_state

TECHNICAL = {"503_CONGESTION", "500_SERVER_ERROR", "504_GATEWAY_TIMEOUT", "429_TOO_MANY_REQUESTS", "408_REQUEST_TIMEOUT"}
CONNECTED = {"ANSWERED", "CALLBACK_REQUESTED", "NOT_INTERESTED"}
BUSINESS = {"BUSY", "NO_ANSWER", "VOICEMAIL", "WRONG_NUMBER"}
KNOWN = TECHNICAL | CONNECTED | BUSINESS | {"DROP_TRAFFIC"}


def aggregate_mapper(previous: dict[str, Any] | None, item: RedisCDREnvelope):
    state = dict(previous or {"events": {}, "max_event_time": None, "revisions": {}, "too_late": [], "window_counts": {}, "finalized_keys": {}})
    state.setdefault("finalized_keys", {})
    call_id = str(item.cdr["call_id"])
    if call_id in state["events"]:
        return state, []
    event = dict(item.cdr)
    event["received_at"] = item.received_at.isoformat()
    state["events"][call_id] = event
    event_time = datetime.fromisoformat(str(event["start_time"]).replace("Z", "+00:00")).astimezone(timezone.utc)
    old_max = state.get("max_event_time")
    is_late = old_max is not None and event_time.isoformat() < old_max
    state["max_event_time"] = max(event_time.isoformat(), old_max or event_time.isoformat())
    watermark_lag = float(os.getenv("BYTEWAX_WATERMARK_LAG_SECONDS", "900"))
    allowed_lateness = float(os.getenv("BYTEWAX_ALLOWED_LATENESS_SECONDS", "900"))
    max_event = datetime.fromisoformat(state["max_event_time"])
    watermark = max_event.timestamp() - watermark_lag
    if event_time.timestamp() < watermark - allowed_lateness:
        state["too_late"].append(call_id)
        return state, [{"source_envelope": item, "observations": [{
            "kind": "TOO_LATE_EVENT", "classification": "TOO_LATE", "call_id": int(call_id),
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
            prior_count = state["window_counts"].get(key)
            current_count = len(rows)
            state["window_counts"][key] = current_count
            finalized = end <= watermark
            if is_late or prior_count is not None and prior_count != current_count:
                kind, classification = "CORRECTION", "LATE_CORRECTION"
            else:
                kind = "FINALIZED" if finalized else "PROVISIONAL"
                classification = kind
            observations.append({
                "kind": kind, "classification": classification, "window_minutes": minutes,
                "window_start": start.isoformat(), "window_end": datetime.fromtimestamp(end, timezone.utc).isoformat(),
                "scope": scope, "dimension": dimension, "calls_total": len(rows),
                "calls_answered": sum(r.get("result_code") == "ANSWERED" for r in rows),
                "calls_connected": sum(r.get("result_code") in CONNECTED for r in rows),
                "technical_failures": sum(r.get("result_code") in TECHNICAL for r in rows),
                "business_failures": sum(r.get("result_code") in BUSINESS for r in rows),
                "unknown_results": sum(r.get("result_code") not in KNOWN for r in rows),
                "revision": revision,
                "watermark": datetime.fromtimestamp(watermark, timezone.utc).isoformat(),
                "allowed_lateness_seconds": allowed_lateness,
                "finalized": end <= watermark,
                "arrival_lag_seconds": (item.received_at - event_time).total_seconds(),
                "received_at": item.received_at.isoformat(),
            })
        # Error grains use the same public window key and canonical technical
        # result mapping as call_timeseries_error_detail.
        error_rows = [r for r in state["events"].values() if start <= datetime.fromisoformat(str(r["start_time"]).replace("Z", "+00:00")).astimezone(timezone.utc) < datetime.fromtimestamp(end, timezone.utc) and str(r.get("result_code")) in {"503_CONGESTION", "500_SERVER_ERROR", "504_GATEWAY_TIMEOUT", "429_TOO_MANY_REQUESTS", "408_REQUEST_TIMEOUT"}]
        for code in sorted({str(r["result_code"]) for r in error_rows}):
            code_rows = [r for r in error_rows if str(r["result_code"]) == code]
            groups = [("ERROR_CODE", code, code_rows)]
            groups.extend(("CARRIER_ERROR", f"{carrier}|{code}", [r for r in code_rows if str(r.get("carrier") or "UNKNOWN") == carrier]) for carrier in sorted({str(r.get("carrier") or "UNKNOWN") for r in code_rows}))
            for scope, dimension, rows in groups:
                key = f"{minutes}|{start.isoformat()}|{scope}|{dimension}"
                revision = int(state["revisions"].get(key, 0)); state["revisions"][key] = revision + 1
                observations.append({"kind": "ERROR_GRAIN", "classification": "CORRECTION" if is_late else "PROVISIONAL", "window_minutes": minutes, "window_start": start.isoformat(), "window_end": datetime.fromtimestamp(end, timezone.utc).isoformat(), "scope": scope, "dimension": dimension, "calls_total": len(rows), "error_count": len(rows), "technical_failures": len(rows), "revision": revision, "watermark": datetime.fromtimestamp(watermark, timezone.utc).isoformat(), "allowed_lateness_seconds": allowed_lateness, "finalized": end <= watermark, "arrival_lag_seconds": (item.received_at - event_time).total_seconds(), "received_at": item.received_at.isoformat()})
    # Watermark advancement must emit finalization even when no new CDR falls
    # in an already-closed window. This is deliberately an output sweep, not
    # a second source of metrics: rows are rebuilt from the same event state.
    for key, current_count in list(state["window_counts"].items()):
        minutes_s, start_s, scope, dimension_s = key.split("|", 3)
        minutes = int(minutes_s)
        start = datetime.fromisoformat(start_s)
        end_dt = start + timedelta(minutes=minutes)
        if end_dt.timestamp() > watermark or key in state["finalized_keys"]:
            continue
        rows = _rows_for_key(state["events"].values(), start, end_dt, scope, None if dimension_s == "None" else dimension_s)
        if not rows:
            continue
        revision = int(state["revisions"].get(key, 0))
        state["revisions"][key] = revision + 1
        state["finalized_keys"][key] = revision
        observations.append({
            "kind": "FINALIZED", "classification": "FINALIZED", "window_minutes": minutes,
            "window_start": start.isoformat(), "window_end": end_dt.isoformat(),
            "scope": scope, "dimension": None if dimension_s == "None" else dimension_s,
            "calls_total": len(rows),
            "calls_answered": sum(r.get("result_code") == "ANSWERED" for r in rows),
            "calls_connected": sum(r.get("result_code") in CONNECTED for r in rows),
            "technical_failures": sum(r.get("result_code") in TECHNICAL for r in rows),
            "business_failures": sum(r.get("result_code") in BUSINESS for r in rows),
            "unknown_results": sum(r.get("result_code") not in KNOWN for r in rows),
            "revision": revision, "watermark": datetime.fromtimestamp(watermark, timezone.utc).isoformat(),
            "allowed_lateness_seconds": allowed_lateness, "finalized": True,
            "arrival_lag_seconds": (item.received_at - event_time).total_seconds(),
            "received_at": item.received_at.isoformat(),
        })
    safety = timedelta(seconds=float(os.getenv("BYTEWAX_RECOVERY_SAFETY_MARGIN_SECONDS", "3600")))
    state["retention_last_cleanup"] = cleanup_aggregation_state(
        state, watermark=datetime.fromtimestamp(watermark, timezone.utc),
        allowed_lateness=timedelta(seconds=allowed_lateness), recovery_safety_margin=safety,
    )
    # One output envelope per source CDR. The sink can persist every
    # observation and ACK the Redis message exactly once.
    return state, [{"source_envelope": item, "observations": observations}]


def _groups(events, start, end):
    rows = [row for row in events if start <= datetime.fromisoformat(str(row["start_time"]).replace("Z", "+00:00")).astimezone(timezone.utc) < datetime.fromtimestamp(end, timezone.utc)]
    yield "SYSTEM", None, rows
    carriers = sorted({str(row.get("carrier") or "UNKNOWN") for row in rows})
    for carrier in carriers:
        yield "CARRIER", carrier, [row for row in rows if str(row.get("carrier") or "UNKNOWN") == carrier]


def _rows_for_key(events, start, end, scope, dimension):
    rows = list(events)
    rows = [row for row in rows if start <= datetime.fromisoformat(str(row["start_time"]).replace("Z", "+00:00")).astimezone(timezone.utc) < end]
    if scope == "SYSTEM": return rows
    if scope == "CARRIER": return [row for row in rows if str(row.get("carrier") or "UNKNOWN") == dimension]
    if scope == "ERROR_CODE": return [row for row in rows if str(row.get("result_code")) == dimension]
    if scope == "CARRIER_ERROR":
        carrier, code = dimension.split("|", 1)
        return [row for row in rows if str(row.get("carrier") or "UNKNOWN") == carrier and str(row.get("result_code")) == code]
    return []
