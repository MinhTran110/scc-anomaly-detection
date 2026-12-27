"""Deterministic, synthetic CDR scenarios used by the existing producer/tests.

The generator creates valid completed CDR payloads and a separate delivery
plan. Delivery anomalies (duplicates, missing records, reordering and late
records) are never silently changed into invalid CDRs and are not enabled for
the legacy-compatible producer profile by default.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import random
from typing import Any, Iterable

try:
    from .cdr_contract import validate_cdr
    from .time_mode import ExecutionMode, mode_metadata
except ImportError:
    from cdr_contract import validate_cdr
    from time_mode import ExecutionMode, mode_metadata


TECHNICAL_ERRORS = (
    "503_CONGESTION",
    "500_SERVER_ERROR",
    "504_GATEWAY_TIMEOUT",
    "429_TOO_MANY_REQUESTS",
    "408_REQUEST_TIMEOUT",
)
RESULTS = ("ANSWERED", "NO_ANSWER", "BUSY", "CALLBACK_REQUESTED", "VOICEMAIL")
CARRIERS = ("VIETTEL", "VNPT", "MOBIFONE")


@dataclass(frozen=True)
class ScenarioProfile:
    name: str
    base_volume: int
    volume_noise: float
    campaign_ids: tuple[int, ...]
    campaign_hours: dict[int, tuple[tuple[int, int], ...]]
    carrier_weights: tuple[float, float, float]
    answered_duration: tuple[float, float]
    non_answered_duration: tuple[int, int]
    error_duration: tuple[int, int]
    duplicate_rate: float = 0.0
    missing_rate: float = 0.0
    late_rate: float = 0.0
    spike_buckets: tuple[str, ...] = ()
    drop_buckets: tuple[str, ...] = ()
    carrier_outage_bucket: str | None = None


PROFILES: dict[str, ScenarioProfile] = {
    "legacy_compatible": ScenarioProfile(
        "legacy_compatible", 180, 35, (1,), {1: ((8, 17),)}, (0.55, 0.30, 0.15),
        (105.0, 38.0), (5, 20), (1, 4), spike_buckets=("10:00",),
        drop_buckets=("11:15",), carrier_outage_bucket="14:00",
    ),
    "diverse_irregular": ScenarioProfile(
        "diverse_irregular", 220, 55, (1, 2, 3),
        {1: ((8, 12),), 2: ((13, 17),), 3: ((10, 11), (15, 16))},
        (0.50, 0.30, 0.20), (110.0, 55.0), (4, 35), (1, 5),
        spike_buckets=("10:00", "15:15"), drop_buckets=("11:30",), carrier_outage_bucket="14:00",
    ),
    "replay_edge_cases": ScenarioProfile(
        "replay_edge_cases", 80, 15, (1, 2),
        {1: ((8, 17),), 2: ((9, 10), (14, 15))},
        (0.45, 0.35, 0.20), (90.0, 25.0), (5, 25), (1, 4),
        duplicate_rate=0.04, missing_rate=0.03, late_rate=0.08,
        spike_buckets=("09:15",), drop_buckets=("16:00",), carrier_outage_bucket="14:15",
    ),
}


@dataclass
class GeneratedScenario:
    records: list[dict[str, Any]]
    delivery_events: list[dict[str, Any]]
    labels: dict[int, str]
    metadata: dict[str, Any]


def get_profile(name: str = "legacy_compatible") -> ScenarioProfile:
    try:
        return PROFILES[name]
    except KeyError as exc:
        raise ValueError(f"unknown mock CDR profile: {name}; choose from {sorted(PROFILES)}") from exc


class MockCDRGenerator:
    def __init__(
        self,
        *,
        seed: int = 20261217,
        profile: str = "legacy_compatible",
        employee_ids: tuple[int, ...] = (2, 3, 4, 5, 6),
    ):
        self.seed = int(seed)
        self.profile = get_profile(profile)
        self.employee_ids = tuple(employee_ids) if employee_ids else (2, 3, 4, 5, 6)
        self.rng = random.Random(self.seed)

    def _active_campaign(self, start: datetime) -> int:
        active = [
            campaign for campaign, ranges in self.profile.campaign_hours.items()
            if any(begin <= start.hour < end for begin, end in ranges)
        ]
        return self.rng.choice(active) if active else self.profile.campaign_ids[0]

    def _duration(self, result: str) -> int:
        if result in TECHNICAL_ERRORS:
            return self.rng.randint(*self.profile.error_duration)
        if result == "ANSWERED":
            return max(1, int(round(self.rng.gauss(*self.profile.answered_duration))))
        return self.rng.randint(*self.profile.non_answered_duration)

    def bucket_records(
        self,
        bucket_start: datetime,
        *,
        call_id_start: int,
        volume: int | None = None,
        scenario: str | None = None,
        outage_carrier: str | None = None,
    ) -> tuple[list[dict[str, Any]], dict[int, str]]:
        minute = bucket_start.strftime("%H:%M")
        scenario = scenario or "NORMAL"
        if volume is None:
            volume = max(0, int(round(self.rng.gauss(self.profile.base_volume, self.profile.volume_noise))))
        if minute in self.profile.spike_buckets:
            volume = max(volume, int(self.profile.base_volume * 4.0))
            scenario = "TRAFFIC_SPIKE"
        if minute in self.profile.drop_buckets:
            volume = 0
            scenario = "TRAFFIC_DROP"
        outage = minute == self.profile.carrier_outage_bucket
        outage_carrier = outage_carrier or CARRIERS[self.rng.randrange(len(CARRIERS))]
        records: list[dict[str, Any]] = []
        labels: dict[int, str] = {}
        offsets = sorted(self.rng.randint(5, 895) for _ in range(volume))
        for offset in offsets:
            start = bucket_start + timedelta(seconds=offset)
            carrier = self.rng.choices(CARRIERS, weights=self.profile.carrier_weights, k=1)[0]
            result = self.rng.choices(RESULTS, weights=(0.55, 0.25, 0.10, 0.07, 0.03), k=1)[0]
            label = scenario
            if outage and self.rng.random() < 0.65:
                carrier, result, label = outage_carrier, "503_CONGESTION", "CARRIER_DEGRADATION"
            elif self.rng.random() < 0.02:
                result, label = self.rng.choice(TECHNICAL_ERRORS), "TECHNICAL_FAILURE"
            duration = self._duration(result)
            call_id = call_id_start + len(records)
            record = {
                "call_id": call_id,
                "campaign_id": self._active_campaign(start),
                "customer_id": self.rng.randint(1, 100000),
                "employee_id": self.rng.choice(self.employee_ids),
                "start_time": start.strftime("%Y-%m-%d %H:%M:%S"),
                "end_time": (start + timedelta(seconds=duration)).strftime("%Y-%m-%d %H:%M:%S"),
                "duration": duration,
                "result_code": result,
                "carrier": carrier,
            }
            records.append(validate_cdr(record))
            labels[call_id] = label
        return records, labels

    def generate_day(self, day: datetime, *, call_id_start: int = 100000) -> GeneratedScenario:
        records: list[dict[str, Any]] = []
        labels: dict[int, str] = {}
        for index in range(38):
            bucket = day.replace(hour=8, minute=0, second=0, microsecond=0) + timedelta(minutes=index * 15)
            batch, batch_labels = self.bucket_records(bucket, call_id_start=call_id_start + len(records))
            records.extend(batch)
            labels.update(batch_labels)

        delivery_events: list[dict[str, Any]] = []
        for record in records:
            if self.rng.random() < self.profile.missing_rate:
                delivery_events.append({"kind": "MISSING", "record": record})
                continue
            delivery_events.append({"kind": "ON_TIME", "record": record})
            if self.rng.random() < self.profile.duplicate_rate:
                delivery_events.append({"kind": "DUPLICATE", "record": dict(record)})
        self.rng.shuffle(delivery_events)
        late = [event for event in delivery_events if self.rng.random() < self.profile.late_rate]
        for event in late:
            event["kind"] = "LATE"
        delivery_events.sort(key=lambda event: event["kind"] == "LATE")
        return GeneratedScenario(
            records=records,
            delivery_events=delivery_events,
            labels=labels,
            metadata={**mode_metadata(ExecutionMode.ACCELERATED_SIMULATION, seed=self.seed, profile=self.profile.name), "day": day.strftime("%Y-%m-%d"), "record_count": len(records)},
        )

    def generate_wall_clock_fixture(
        self, *, now: datetime, count: int = 100, call_id_start: int = 900000
    ) -> GeneratedScenario:
        """Generate CDRs near ``now`` for latency/freshness tests only."""
        if now.tzinfo is None:
            raise ValueError("wall-clock fixture time must be timezone-aware")
        records: list[dict[str, Any]] = []
        labels: dict[int, str] = {}
        base = now.astimezone(timezone.utc).replace(microsecond=0) - timedelta(seconds=count)
        for offset in range(count):
            start = base + timedelta(seconds=offset)
            result = self.rng.choice(RESULTS)
            duration = self._duration(result)
            call_id = call_id_start + offset
            record = validate_cdr({
                "call_id": call_id,
                "campaign_id": self._active_campaign(start),
                "customer_id": self.rng.randint(1, 100000),
                "employee_id": self.rng.choice(self.employee_ids),
                "start_time": start.isoformat(),
                "end_time": (start + timedelta(seconds=duration)).isoformat(),
                "duration": duration,
                "result_code": result,
                "carrier": self.rng.choice(CARRIERS),
            })
            records.append(record)
            labels[call_id] = "NORMAL"
        return GeneratedScenario(
            records=records,
            delivery_events=[{"kind": "ON_TIME", "record": row} for row in records],
            labels=labels,
            metadata={**mode_metadata(ExecutionMode.WALL_CLOCK_FIXTURE, seed=self.seed, profile=self.profile.name), "record_count": len(records), "reference_time": now.isoformat()},
        )


def profile_names() -> tuple[str, ...]:
    return tuple(sorted(PROFILES))
