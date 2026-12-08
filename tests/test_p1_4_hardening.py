from datetime import datetime, timedelta, timezone

import pytest

from anomaly_detection_python.p1_4_hardening import (
    Incident, ShadowState, advance_alert, advance_shadow_state, candidate_identity,
    incident_identity, latency_measurements, review_incident,
)

UTC = timezone.utc
T0 = datetime(2026, 1, 1, tzinfo=UTC)


def test_incident_allows_unreviewed_nullable_fields():
    item = Incident(incident_identity("SYSTEM", None, T0), "SYSTEM", None, T0)
    assert item.review_label == "UNREVIEWED"
    assert item.error_signature is None


def test_invalid_label_and_time_are_rejected():
    with pytest.raises(ValueError):
        Incident("x", "CARRIER", "A", T0, review_label="FALSE")
    with pytest.raises(ValueError):
        Incident("x", "CARRIER", "A", T0, T0 - timedelta(seconds=1))


def test_identity_is_stable_and_scope_specific():
    assert incident_identity("CARRIER", "A", T0) == incident_identity("CARRIER", "A", T0)
    assert incident_identity("CARRIER", "A", T0) != incident_identity("CARRIER", "B", T0)
    assert candidate_identity("CARRIER", "A", "rate", T0) != candidate_identity("CARRIER", "A", "count", T0)


def test_review_preserves_original_unreviewed_value():
    original = Incident("GT-1", "CARRIER", "A", T0)
    reviewed = review_incident(original, "CONFIRMED")
    assert original.review_label == "UNREVIEWED"
    assert reviewed.review_label == "CONFIRMED"


def test_duplicate_evaluation_does_not_increment_streak_twice():
    observation = {"candidate_status": "CANDIDATE_LOCALIZED_DEGRADATION"}
    first = advance_shadow_state(ShadowState(), observation, "eval-1")
    assert advance_shadow_state(first, observation, "eval-1") == first
    assert advance_shadow_state(first, observation, "eval-2").persistence_streak == 2


def test_alert_recovery_is_distinct_and_deduplicated():
    opened = advance_alert(None, "anomalous", T0)
    updated = advance_alert(opened, "anomalous", T0 + timedelta(minutes=15))
    recovering = advance_alert(updated, "healthy", T0 + timedelta(minutes=30))
    assert updated["first_detected_at"] == T0
    assert recovering["state"] == "RECOVERING"


def test_missing_latency_endpoints_are_not_inferred():
    result = latency_measurements({"received_at": T0, "processed_at": T0 + timedelta(seconds=2)})
    assert result["ingestion_latency"] == 2
    assert result["event_time_delay"] is None
