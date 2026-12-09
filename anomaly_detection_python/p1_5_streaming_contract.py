"""P1.5-A pure contracts for replay and event-time measurement.

This module intentionally has no Bytewax graph, Redis writes, PostgreSQL
writes, ACKs, or alert side effects. It is the stable boundary for the later
Bytewax flow and can be tested without external services.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping

try:
    from cdr_contract import validate_cdr
except ImportError:
    from anomaly_detection_python.cdr_contract import validate_cdr


STREAMING_CONTRACT_VERSION = "p1.5-a.v1"
WINDOW_SIZES_MINUTES = (1, 5, 15)


def _utc(value: datetime | str, field: str) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware UTC")
    return value.astimezone(timezone.utc)


def validate_stream_event(record: Mapping[str, Any]) -> dict[str, Any]:
    """Validate one CDR through the existing canonical contract."""
    return validate_cdr(record)


def event_time(record: Mapping[str, Any]) -> datetime:
    """Return the event-time field used by all initial streaming windows."""
    return _utc(record["start_time"], "start_time")


def event_identity(record: Mapping[str, Any]) -> int:
    """Return the CDR identity, independent of a Redis stream message ID."""
    return int(record["call_id"])


def window_start(value: datetime | str, minutes: int) -> datetime:
    """Return a UTC half-open tumbling-window start."""
    if minutes not in WINDOW_SIZES_MINUTES:
        raise ValueError(f"unsupported window size: {minutes}")
    timestamp = _utc(value, "event_time")
    epoch_seconds = int(timestamp.timestamp())
    size_seconds = minutes * 60
    return datetime.fromtimestamp(epoch_seconds - epoch_seconds % size_seconds, tz=timezone.utc)


@dataclass(frozen=True)
class StreamingObservation:
    """Deterministic comparison record; not a persistence schema."""

    window_minutes: int
    window_start: datetime
    window_end: datetime
    scope: str
    dimension: str | None
    calls_total: int
    technical_failures: int
    business_failures: int
    unknown_results: int
    revision: int = 0
    finalized: bool = False
    contract_version: str = STREAMING_CONTRACT_VERSION


def receive_delay_seconds(record: Mapping[str, Any], received_at: datetime | str) -> float:
    """Measure actual start-time to receive-time delay; never infer it."""
    delay = (_utc(received_at, "received_at") - event_time(record)).total_seconds()
    return delay


def latency_summary(delays: list[float]) -> dict[str, float | int | None]:
    """Return reproducible p50/p95/p99 delay statistics."""
    if not delays:
        return {"count": 0, "p50": None, "p95": None, "p99": None, "negative_count": 0}
    ordered = sorted(float(value) for value in delays)

    def percentile(percent: float) -> float:
        index = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * percent)))
        return ordered[index]

    return {
        "count": len(ordered),
        "p50": percentile(0.50),
        "p95": percentile(0.95),
        "p99": percentile(0.99),
        "negative_count": sum(value < 0 for value in ordered),
    }


def deduplicate_replay(records: list[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Keep identical call-id replays once and expose conflicting payloads."""
    accepted: dict[int, dict[str, Any]] = {}
    conflicts: list[dict[str, Any]] = []
    for raw in records:
        current = validate_stream_event(raw)
        call_id = event_identity(current)
        previous = accepted.get(call_id)
        if previous is None:
            accepted[call_id] = current
        elif previous != current:
            conflicts.append(current)
    return list(accepted.values()), conflicts
