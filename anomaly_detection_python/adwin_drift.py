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
        epsilon = math.sqrt(0.5 * math.log(2.0 / self.delta) * (1 / n0 + 1 / n1))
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
