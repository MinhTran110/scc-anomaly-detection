"""Execution-mode metadata for synthetic and wall-clock fixtures.

Execution mode is provenance metadata; it never rewrites the CDR business
event time. Accelerated simulation must not be used to claim live latency.
"""
from __future__ import annotations

from enum import StrEnum
from typing import Any


class ExecutionMode(StrEnum):
    ACCELERATED_SIMULATION = "ACCELERATED_SIMULATION"
    WALL_CLOCK_FIXTURE = "WALL_CLOCK_FIXTURE"


def mode_metadata(mode: ExecutionMode | str, *, seed: int | None = None, profile: str | None = None) -> dict[str, Any]:
    mode = ExecutionMode(mode)
    return {
        "execution_mode": mode.value,
        "clock_reference": "UTC",
        "latency_interpretation": (
            "NOT_VALID_FOR_INGESTION_SLO"
            if mode is ExecutionMode.ACCELERATED_SIMULATION
            else "ELIGIBLE"
        ),
        "simulation_seed": seed,
        "simulation_profile": profile,
    }
