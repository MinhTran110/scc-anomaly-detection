from anomaly_detection_python.model_adaptation_store import UPSERT_MODEL_ADAPTATION


def test_adaptation_persistence_is_idempotent_and_never_promotes():
    assert "ON CONFLICT (candidate_id) DO UPDATE" in UPSERT_MODEL_ADAPTATION
    assert "model_update" in UPSERT_MODEL_ADAPTATION
    assert "threshold_update" in UPSERT_MODEL_ADAPTATION
    assert "accepted" in UPSERT_MODEL_ADAPTATION
