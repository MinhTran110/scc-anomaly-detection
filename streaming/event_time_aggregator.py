"""Pure P1.5 event-time aggregation for replay/shadow validation.

This module has no Redis, PostgreSQL, Bytewax, or alert side effects. It is
intentionally deterministic so its output can be compared with SQL raw
recomputation before it is wired into a live Bytewax dataflow.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping

try:
    from anomaly_detection_python.canonical_metrics import metric_counts
    from anomaly_detection_python.cdr_contract import validate_cdr
    from anomaly_detection_python.result_mapping import TECHNICAL_FAILURE_RESULTS
except ImportError:
    from canonical_metrics import metric_counts
    from cdr_contract import validate_cdr
    from result_mapping import TECHNICAL_FAILURE_RESULTS


WINDOW_MINUTES = (1, 5, 15)


def _utc(value: Any) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("event time must be timezone-aware")
    return value.astimezone(timezone.utc)


def _window_start(value: datetime, minutes: int) -> datetime:
    epoch = int(value.timestamp())
    size = minutes * 60
    return datetime.fromtimestamp(epoch - epoch % size, tz=timezone.utc)


@dataclass(frozen=True)
class WindowObservation:
    window_minutes: int
    window_start: datetime
    window_end: datetime
    scope: str
    dimension: str | None
    calls_total: int
    calls_answered: int
    calls_connected: int
    technical_failures: int
    business_failures: int
    unknown_results: int
    error_counts: tuple[tuple[str, int], ...]
    revision: int
    finalized: bool


class EventTimeAggregator:
    """Deterministic event-time accumulator with bounded lateness semantics."""

    def __init__(self, *, allowed_lateness: timedelta = timedelta(minutes=15),
                 watermark_lag: timedelta = timedelta(0)):
        self.allowed_lateness = allowed_lateness
        self.watermark_lag = watermark_lag
        self._events: dict[int, dict[str, Any]] = {}
        self._conflicts: list[dict[str, Any]] = []
        self._too_late: list[dict[str, Any]] = []
        self._max_event_time: datetime | None = None
        self._revisions: dict[tuple[int, datetime, str, str | None], int] = {}

    @property
    def conflicts(self) -> list[dict[str, Any]]:
        return list(self._conflicts)

    @property
    def too_late(self) -> list[dict[str, Any]]:
        return list(self._too_late)

    @property
    def watermark(self) -> datetime | None:
        if self._max_event_time is None:
            return None
        return self._max_event_time - self.watermark_lag

    def add(self, raw: Mapping[str, Any]) -> str:
        event = validate_cdr(raw)
        event_time = _utc(event["start_time"])
        self._max_event_time = max(self._max_event_time or event_time, event_time)
        call_id = int(event["call_id"])
        previous = self._events.get(call_id)
        if previous is not None:
            if previous == event:
                return "DUPLICATE"
            self._conflicts.append(event)
            return "CONFLICT"
        watermark = self.watermark
        if watermark is not None and event_time < watermark - self.allowed_lateness:
            self._too_late.append(event)
            return "TOO_LATE"
        self._events[call_id] = event
        return "ACCEPTED"

    def observations(self, *, finalized_only: bool = False) -> list[WindowObservation]:
        events = list(self._events.values())
        output: list[WindowObservation] = []
        for minutes in WINDOW_MINUTES:
            groups: dict[tuple[datetime, str, str | None], list[Mapping[str, Any]]] = {}
            for event in events:
                start = _window_start(_utc(event["start_time"]), minutes)
                groups.setdefault((start, "SYSTEM", None), []).append(event)
                carrier = str(event.get("carrier") or "UNKNOWN").strip() or "UNKNOWN"
                groups.setdefault((start, "CARRIER", carrier), []).append(event)
                for code in TECHNICAL_FAILURE_RESULTS:
                    if event.get("result_code") == code:
                        groups.setdefault((start, "ERROR_CODE", code), []).append(event)
                        groups.setdefault((start, "CARRIER_ERROR", f"{carrier}|{code}"), []).append(event)
            for (start, scope, dimension), rows in sorted(groups.items()):
                counts = metric_counts(rows)
                error_counts: dict[str, int] = {}
                for row in rows:
                    code = row.get("result_code")
                    if code in TECHNICAL_FAILURE_RESULTS:
                        error_counts[str(code)] = error_counts.get(str(code), 0) + 1
                end = start + timedelta(minutes=minutes)
                finalized = self.watermark is not None and end <= self.watermark
                key = (minutes, start, scope, dimension)
                revision = self._revisions.get(key, 0)
                self._revisions[key] = revision + 1
                observation = WindowObservation(
                    minutes, start, end, scope, dimension,
                    counts["calls_total"], counts["calls_answered"], counts["calls_connected"],
                    counts["technical_failures"], counts["business_failures"], counts["unknown_results"],
                    tuple(sorted(error_counts.items())), revision, finalized,
                )
                if not finalized_only or finalized:
                    output.append(observation)
        return output
