"""P1.5 shadow reconciliation between event-time output and raw CDRs."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from .event_time_aggregator import EventTimeAggregator, WindowObservation


@dataclass(frozen=True)
class ReconciliationMismatch:
    window_minutes: int
    window_start: str
    scope: str
    dimension: str | None
    field: str
    expected: Any
    actual: Any


def expected_observations(records: Iterable[Mapping[str, Any]]) -> list[WindowObservation]:
    agg = EventTimeAggregator()
    for record in records:
        agg.add(record)
    return agg.observations()


def compare_observations(expected: Iterable[WindowObservation], actual: Iterable[WindowObservation]) -> list[ReconciliationMismatch]:
    fields = (
        "calls_total", "calls_answered", "calls_connected", "technical_failures",
        "business_failures", "unknown_results", "error_counts",
    )
    expected_map = {_key(item): item for item in expected}
    actual_map = {_key(item): item for item in actual}
    mismatches: list[ReconciliationMismatch] = []
    for key in sorted(set(expected_map) | set(actual_map), key=str):
        left, right = expected_map.get(key), actual_map.get(key)
        if left is None or right is None:
            mismatches.append(ReconciliationMismatch(key[0], key[1], key[2], key[3], "row", bool(left), bool(right)))
            continue
        for field in fields:
            expected_value, actual_value = getattr(left, field), getattr(right, field)
            if expected_value != actual_value:
                mismatches.append(ReconciliationMismatch(key[0], key[1], key[2], key[3], field, expected_value, actual_value))
    return mismatches


def _key(item: WindowObservation) -> tuple[int, str, str, str | None]:
    return (item.window_minutes, item.window_start.isoformat(), item.scope, item.dimension)


def compare_raw_to_observations(records: Iterable[Mapping[str, Any]], actual: Iterable[WindowObservation]) -> list[ReconciliationMismatch]:
    """Build the independent raw baseline, then compare every required grain."""
    expected = expected_observations(records)
    return compare_observations(expected, actual)
