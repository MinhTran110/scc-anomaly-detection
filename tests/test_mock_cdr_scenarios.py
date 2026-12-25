from datetime import datetime

from anomaly_detection_python.cdr_contract import validate_cdr
from anomaly_detection_python.mock_cdr_scenarios import MockCDRGenerator, profile_names


def test_profiles_are_available_and_reproducible():
    assert {"legacy_compatible", "diverse_irregular", "replay_edge_cases"}.issubset(profile_names())
    day = datetime(2027, 1, 5, 8, 0)
    first = MockCDRGenerator(seed=11, profile="diverse_irregular").generate_day(day)
    second = MockCDRGenerator(seed=11, profile="diverse_irregular").generate_day(day)
    assert first.records == second.records
    assert first.delivery_events == second.delivery_events
    assert first.labels == second.labels
    assert first.metadata == second.metadata


def test_diverse_profile_has_dimensions_duration_and_labels():
    result = MockCDRGenerator(seed=7, profile="diverse_irregular").generate_day(datetime(2027, 1, 5, 8, 0))
    assert len(result.records) > 0
    assert len({row["carrier"] for row in result.records}) >= 2
    assert len({row["campaign_id"] for row in result.records}) >= 2
    assert len({row["duration"] for row in result.records}) > 3
    assert set(result.labels.values()) & {"TRAFFIC_SPIKE", "TRAFFIC_DROP", "CARRIER_DEGRADATION"}
    assert all(validate_cdr(row) == row for row in result.records)


def test_edge_profile_has_delivery_anomalies_without_invalidating_cdrs():
    result = MockCDRGenerator(seed=3, profile="replay_edge_cases").generate_day(datetime(2027, 1, 5, 8, 0))
    kinds = {event["kind"] for event in result.delivery_events}
    assert "DUPLICATE" in kinds or "MISSING" in kinds or "LATE" in kinds
    assert all(row["end_time"] >= row["start_time"] for row in result.records)
