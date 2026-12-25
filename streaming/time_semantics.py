"""Explicit time-semantics policy for shadow telemetry.

This module never rewrites the CDR event time. It only classifies its
relationship to processing time and calculates telemetry durations when the
required timestamps exist.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Mapping


def parse_time(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def time_quality(event_time: Any, received_at: Any, *, future_tolerance: timedelta = timedelta(seconds=5)) -> str:
    event = parse_time(event_time)
    received = parse_time(received_at)
    if event is None or received is None:
        return "TIME_METADATA_MISSING"
    if event > received + future_tolerance:
        return "FUTURE_DATED_EVENT"
    return "VALID_EVENT_TIME"


def duration_seconds(start: Any, end: Any) -> float | None:
    left, right = parse_time(start), parse_time(end)
    if left is None or right is None:
        return None
    return (right - left).total_seconds()


def time_telemetry(event: Mapping[str, Any], *, processed_at: Any = None, output_written_at: Any = None) -> dict[str, Any]:
    event_time = event.get("start_time")
    received_at = event.get("received_at")
    result = {
        "event_time": event_time,
        "received_at": received_at,
        "processed_at": processed_at,
        "output_written_at": output_written_at,
        "event_time_quality": time_quality(event_time, received_at),
        "event_time_delay_seconds": duration_seconds(event_time, received_at),
        "processing_duration_seconds": duration_seconds(received_at, processed_at),
        "persistence_duration_seconds": duration_seconds(processed_at, output_written_at),
        "end_to_end_duration_seconds": duration_seconds(event_time, output_written_at),
    }
    # A future event is telemetry quality, not an instruction to rewrite CDR time.
    result["latency_interpretation"] = (
        "NOT_VALID_FOR_INGESTION_SLO" if result["event_time_quality"] == "FUTURE_DATED_EVENT" else "ELIGIBLE"
    )
    return result
