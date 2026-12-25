from datetime import datetime, timezone

from anomaly_detection_python.mock_cdr_scenarios import MockCDRGenerator
from anomaly_detection_python.time_mode import ExecutionMode, mode_metadata


def test_accelerated_mode_is_explicit_and_not_latency_eligible():
    result = MockCDRGenerator(seed=1, profile="diverse_irregular").generate_day(datetime(2027, 1, 5, 8))
    assert result.metadata["execution_mode"] == ExecutionMode.ACCELERATED_SIMULATION
    assert result.metadata["latency_interpretation"] == "NOT_VALID_FOR_INGESTION_SLO"


def test_wall_clock_fixture_is_near_reference_time_and_latency_eligible():
    now = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc)
    result = MockCDRGenerator(seed=2, profile="diverse_irregular").generate_wall_clock_fixture(now=now, count=10)
    assert result.metadata["execution_mode"] == ExecutionMode.WALL_CLOCK_FIXTURE
    assert result.metadata["latency_interpretation"] == "ELIGIBLE"
    assert result.records[0]["start_time"].startswith("2026-12-17 08:59")
    assert result.records[-1]["end_time"] >= result.records[-1]["start_time"]


def test_mode_metadata_is_explicit():
    assert mode_metadata("ACCELERATED_SIMULATION")["clock_reference"] == "UTC"
