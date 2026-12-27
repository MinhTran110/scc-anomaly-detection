"""Dependency-free ADWIN-style drift signals for research/shadow evaluation.

This module detects changes in numeric signal distributions. It does not emit
anomaly predictions, alerts, threshold changes or model updates.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable


SIGNALS = (
    "technical_failure_rate",
    "connection_rate",
    "total_calls",
    "avg_duration_seconds",
)


@dataclass(frozen=True)
class DriftSignal:
    signal: str
    value: float
    drift: bool
    width: int
    cut: int | None
    mean_before: float | None
    mean_after: float | None
    status: str = "DRIFT_SIGNAL_ONLY"


SIGNAL_DEFAULT_RANGES: dict[str, float] = {
    "technical_failure_rate": 1.0,
    "connection_rate": 1.0,
    "total_calls": 100.0,
    "avg_duration_seconds": 60.0,
}


class ADWINSignal:
    """Small deterministic adaptive-window detector for one numeric signal.

    It keeps a bounded window and tests a recent cut against the older part
    using a Hoeffding-style bound. The detector is intentionally conservative
    and is an evaluation component, not a production learner.
    """

    def __init__(self, *, signal: str, delta: float = 0.002, max_window: int = 256, min_subwindow: int = 5):
        if signal not in SIGNALS:
            raise ValueError(f"unsupported ADWIN signal: {signal}")
        if not 0 < delta < 1:
            raise ValueError("delta must be between 0 and 1")
        self.signal = signal
        self.delta = float(delta)
        self.max_window = int(max_window)
        self.min_subwindow = int(min_subwindow)
        self._values: deque[float] = deque(maxlen=self.max_window)
        self._observations: dict[str, tuple[int, float]] = {}
        self._last_event_time: str | None = None

    @property
    def width(self) -> int:
        return len(self._values)

    def _cut(self) -> tuple[int, float, float] | None:
        n = len(self._values)
        if n < self.min_subwindow * 2:
            return None
        values = list(self._values)
        # Test a recent half against the preceding half. This keeps behavior
        # deterministic and avoids scanning every possible cut.
        left_n = n // 2
        left, right = values[:left_n], values[left_n:]
        return left_n, sum(left) / len(left), sum(right) / len(right)

    def _calculate(self, value: float, *, append: bool = True) -> DriftSignal:
        """Update the numeric window after ordering/idempotency is handled."""
        if append:
            self._values.append(value)
        cut = self._cut()
        if cut is None:
            return DriftSignal(self.signal, value, False, len(self._values), None, None, None)
        cut_index, before, after = cut
        n0 = cut_index; n1 = len(self._values) - cut_index
        # Hoeffding's inequality scales with the bounded value range R.
        # Rate signals stay in [0, 1]; count/duration signals use the observed
        # window spread (floored by a signal-specific minimum scale) so normal
        # jitter in counts/seconds does not trigger false drift.
        if self.signal in {"technical_failure_rate", "connection_rate"}:
            value_range = 1.0
        else:
            observed_span = max(self._values) - min(self._values)
            value_range = max(observed_span, SIGNAL_DEFAULT_RANGES.get(self.signal, 1.0))
        epsilon = value_range * math.sqrt(0.5 * math.log(2.0 / self.delta) * (1 / n0 + 1 / n1))
        drift = abs(after - before) > epsilon
        if drift:
            keep = list(self._values)[cut_index:]
            self._values.clear(); self._values.extend(keep)
        return DriftSignal(self.signal, value, drift, len(self._values), cut_index, before, after)

    def update(self, value: float, *, bucket_time: Any = None, observation_id: str | None = None, revision: int = 0) -> DriftSignal:
        """Process an event-time observation exactly once per revision.

        A repeated revision returns a non-drift duplicate signal. A newer
        revision replaces the previous observation and deterministically
        rebuilds the bounded window in event-time order.
        """
        value = float(value)
        if not math.isfinite(value):
            raise ValueError("ADWIN signal value must be finite")
        if bucket_time is None:
            key = observation_id or str(len(self._observations))
            order = len(self._observations)
            event_key = str(order)
        else:
            parsed = bucket_time if isinstance(bucket_time, datetime) else datetime.fromisoformat(str(bucket_time).replace("Z", "+00:00"))
            event_key = parsed.isoformat()
            key = observation_id or event_key
            order = int(parsed.timestamp() * 1_000_000)
            if self._last_event_time is not None and event_key < self._last_event_time and key not in self._observations:
                raise ValueError("ADWIN observations must be event-time ordered")
            self._last_event_time = max(self._last_event_time or event_key, event_key)
        old = self._observations.get(key)
        if old is not None and revision <= old[0]:
            return DriftSignal(self.signal, value, False, len(self._values), None, None, None, status="DUPLICATE_REVISION")
        self._observations[key] = (int(revision), value)
        self._values.clear()
        for _, (_, stored_value) in sorted(self._observations.items(), key=lambda item: item[0])[-self.max_window:]:
            self._values.append(stored_value)
        # Values already contain the current observation after revision-aware
        # rebuild; calculate without appending it twice.
        return self._calculate(value, append=False)

    def snapshot(self) -> dict[str, Any]:
        return {"signal": self.signal, "delta": self.delta, "max_window": self.max_window, "min_subwindow": self.min_subwindow, "last_event_time": self._last_event_time, "observations": {key: {"revision": rev, "value": val} for key, (rev, val) in self._observations.items()}}

    @classmethod
    def restore(cls, state: dict[str, Any]) -> "ADWINSignal":
        detector = cls(signal=state["signal"], delta=state["delta"], max_window=state["max_window"], min_subwindow=state["min_subwindow"])
        detector._last_event_time = state.get("last_event_time")
        detector._observations = {key: (int(item["revision"]), float(item["value"])) for key, item in state.get("observations", {}).items()}
        detector._values.extend(value for _, value in sorted(detector._observations.values(), key=lambda item: item[0])[-detector.max_window:])
        return detector

    def checkpoint_payload(self) -> dict[str, Any]:
        return self.snapshot()


def evaluate_signals(rows: Iterable[dict], *, delta: float = 0.002) -> list[dict]:
    detectors = {name: ADWINSignal(signal=name, delta=delta) for name in SIGNALS}
    output = []
    ordered = sorted(rows, key=lambda row: (str(row.get("bucket_time", "")), str(row.get("observation_id", ""))))
    for row in ordered:
        signals = {}
        for name, detector in detectors.items():
            if name not in row or row[name] is None:
                signals[name] = {"status": "UNAVAILABLE"}
                continue
            result = detector.update(row[name], bucket_time=row.get("bucket_time"), observation_id=row.get("observation_id"), revision=int(row.get("revision", 0)))
            signals[name] = result.__dict__
        output.append({"bucket_time": row.get("bucket_time"), "signals": signals, "mode": "DRIFT_SIGNAL_ONLY"})
    return output


class TimeConditionedADWIN:
    """Track concept drift independently per (scope, entity_id, hour_of_day).

    In an outbound call center, diurnal swings (e.g. 10:00 Golden Hour vs
    12:00 lunch) are expected seasonality, not concept drift. By isolating one
    ADWIN window per hour slot and excluding CONFIRMED anomalies, drift is
    detected only when a specific hour's behavior shifts persistently across
    multiple days.
    """

    def __init__(
        self,
        *,
        signals: tuple[str, ...] = SIGNALS,
        delta: float = 0.05,
        max_window: int = 128,
        min_subwindow: int = 5,
        excluded_statuses: frozenset[str] = frozenset({"CONFIRMED"}),
    ):
        for sig in signals:
            if sig not in SIGNALS:
                raise ValueError(f"unsupported ADWIN signal: {sig}")
        self.signals = tuple(signals)
        self.delta = float(delta)
        self.max_window = int(max_window)
        self.min_subwindow = int(min_subwindow)
        self.excluded_statuses = frozenset(excluded_statuses)
        self._detectors: dict[tuple[str, str, int, str], ADWINSignal] = {}
        self._slot_days: dict[tuple[str, str, int], set[str]] = {}
        self._slot_drift_days: dict[tuple[str, str, int], set[str]] = {}

    def _detector(self, scope: str, entity_id: str, hour: int, signal: str) -> ADWINSignal:
        key = (scope, entity_id, hour, signal)
        if key not in self._detectors:
            self._detectors[key] = ADWINSignal(
                signal=signal,
                delta=self.delta,
                max_window=self.max_window,
                min_subwindow=self.min_subwindow,
            )
        return self._detectors[key]

    @staticmethod
    def _parse_bucket_time(value: Any) -> datetime:
        if isinstance(value, datetime):
            return value
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))

    def update_row(self, row: dict[str, Any]) -> dict[str, Any]:
        """Update only the matching (scope, entity_id, hour) ADWIN slot."""
        bucket_dt = self._parse_bucket_time(row["bucket_time"])
        scope = str(row.get("scope", "SYSTEM"))
        entity_id = str(row.get("entity_id", scope))
        hour = int(row.get("hour", bucket_dt.hour))
        day_str = bucket_dt.date().isoformat()
        slot_key = (scope, entity_id, hour)

        # Never feed confirmed anomalies into the drift detector; otherwise
        # short outages can contaminate the slot baseline.
        if row.get("label_status") in self.excluded_statuses or row.get("confirmed_anomaly") is True:
            return {
                "bucket_time": bucket_dt.isoformat(),
                "scope": scope,
                "entity_id": entity_id,
                "hour": hour,
                "day": day_str,
                "status": "EXCLUDED_CONFIRMED_ANOMALY",
                "signals": {},
                "drifted_signals": [],
                "mode": "DRIFT_SIGNAL_ONLY",
            }

        self._slot_days.setdefault(slot_key, set()).add(day_str)
        signal_outputs: dict[str, Any] = {}
        drifted_signals: list[str] = []
        for name in self.signals:
            value = row.get(name)
            if value is None:
                signal_outputs[name] = {"status": "UNAVAILABLE"}
                continue
            detector = self._detector(scope, entity_id, hour, name)
            res = detector.update(
                float(value),
                bucket_time=bucket_dt,
                observation_id=row.get("observation_id"),
                revision=int(row.get("revision", 0)),
            )
            signal_outputs[name] = res.__dict__
            if res.drift:
                drifted_signals.append(name)

        if drifted_signals:
            self._slot_drift_days.setdefault(slot_key, set()).add(day_str)

        return {
            "bucket_time": bucket_dt.isoformat(),
            "scope": scope,
            "entity_id": entity_id,
            "hour": hour,
            "day": day_str,
            "status": "DRIFT_DETECTED" if drifted_signals else "STABLE",
            "signals": signal_outputs,
            "drifted_signals": drifted_signals,
            "observed_days_in_slot": len(self._slot_days.get(slot_key, set())),
            "drift_days_in_slot": len(self._slot_drift_days.get(slot_key, set())),
            "mode": "DRIFT_SIGNAL_ONLY",
        }

    def evaluate_rows(self, rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        ordered = sorted(
            rows,
            key=lambda r: (str(r.get("bucket_time", "")), str(r.get("observation_id", ""))),
        )
        return [self.update_row(row) for row in ordered]

    def slot_summary(self) -> dict[str, dict[str, Any]]:
        summary: dict[str, dict[str, Any]] = {}
        for slot_key, days in sorted(self._slot_days.items()):
            scope, entity_id, hour = slot_key
            drift_days = sorted(self._slot_drift_days.get(slot_key, set()))
            label = f"{scope}:{entity_id}:h{hour:02d}"
            summary[label] = {
                "scope": scope,
                "entity_id": entity_id,
                "hour": hour,
                "observed_days": len(days),
                "drift_days": drift_days,
                "drift_day_count": len(drift_days),
                "has_drift": bool(drift_days),
            }
        return summary
