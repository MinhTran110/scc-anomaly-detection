from anomaly_detection_python.entity_detection import correlate_shadow_candidates, update_shadow_state


def test_long_candidate_keeps_one_state_and_increments_streak():
    state = None
    for _ in range(4):
        state = update_shadow_state(
            state,
            {"entity_id": "VIETTEL", "candidate_status": "CANDIDATE_LOCALIZED_DEGRADATION"},
            required_persistence=2,
        )
    assert state["state"] == "PERSISTENT_CANDIDATE"
    assert state["persistence_streak"] == 4


def test_recovery_requires_recovery_window():
    state = update_shadow_state(None, {"candidate_status": "CANDIDATE_LOCALIZED_DEGRADATION"})
    state = update_shadow_state(state, {"candidate_status": "OBSERVED_NORMAL"}, recovery_buckets=2)
    assert state["state"] == "RECOVERING"
    state = update_shadow_state(state, {"candidate_status": "OBSERVED_NORMAL"}, recovery_buckets=2)
    assert state["state"] == "RESOLVED"


def test_same_bucket_candidates_share_correlation_id_but_do_not_emit_alert():
    rows = [
        {"bucket_time": "09:00", "entity_id": "VIETTEL", "candidate_status": "CANDIDATE_LOCALIZED_DEGRADATION", "error_signature": "503"},
        {"bucket_time": "09:00", "entity_id": "VNPT", "candidate_status": "CANDIDATE_LOCALIZED_DEGRADATION", "error_signature": "503"},
        {"bucket_time": "09:15", "entity_id": "MOBIFONE", "candidate_status": "CANDIDATE_LOCALIZED_DEGRADATION", "error_signature": "504"},
    ]
    result = correlate_shadow_candidates(rows)
    assert result[0]["correlation_id"] == result[1]["correlation_id"]
    assert result[0]["correlation_scope"] == "SYSTEM_CORRELATED"
    assert result[2]["correlation_scope"] == "ENTITY_LOCAL"
    assert "send" not in result[0]
