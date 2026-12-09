"""P1.5 runtime timestamp measurements with explicit missing values."""
from __future__ import annotations

from datetime import datetime
from typing import Mapping

from anomaly_detection_python.p1_5_streaming_contract import latency_summary


def latency_samples(timestamps: list[Mapping[str, datetime | None]]) -> dict[str, dict[str, float | int | None]]:
    names = ("receive_delay", "processing_latency", "output_latency", "end_to_end_latency")
    values = {name: [] for name in names}
    missing = {name: 0 for name in names}
    for row in timestamps:
        pairs = {
            "receive_delay": ("event_time", "received_at"),
            "processing_latency": ("received_at", "processed_at"),
            "output_latency": ("processed_at", "output_written_at"),
            "end_to_end_latency": ("event_time", "output_written_at"),
        }
        for name, (start, end) in pairs.items():
            left, right = row.get(start), row.get(end)
            if left is None or right is None:
                missing[name] += 1
            else:
                values[name].append((right - left).total_seconds())
    return {
        name: {**latency_summary(values[name]), "missing_count": missing[name]}
        for name in names
    }
