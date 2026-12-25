from scripts.ws4_3_real_statistical_baseline import baseline


def row(entity="SYSTEM"):
    return {"observation_id":"o1","entity_type":entity,"entity_id":entity,"window_start":"2026-01-01T10:00:00+00:00","window_end":"2026-01-01T10:15:00+00:00","window_size_minutes":15,"feature_schema_version":"ws4.1.sql.v1","source_reference":"public.calls_stream","features":{"total_calls":100,"technical_failures":20,"technical_failure_rate":.2}}


def test_real_baseline_preserves_identity_and_score_zero_is_valid():
    result = baseline(row(), "dataset")
    assert result["observation_id"] == "o1"
    assert result["dataset_id"] == "dataset"
    assert result["baseline_score"] is not None


def test_carrier_baseline_is_real_observation_scoped():
    result = baseline(row("CARRIER"), "dataset")
    assert result["entity_type"] == "CARRIER"
    assert "wilson_lower_bound" in result["statistical_result"]
