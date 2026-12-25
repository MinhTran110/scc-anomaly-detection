from scripts.ad4_hst_comparison import select_validation_threshold


def test_hst_threshold_uses_validation_only():
    outputs = [
        {"observation_id": "v1", "status": "SCORED", "score": 0.1},
        {"observation_id": "v2", "status": "SCORED", "score": 0.9},
        {"observation_id": "t1", "status": "SCORED", "score": 0.8},
    ]
    threshold = select_validation_threshold(outputs, {"v1": "NORMAL", "v2": "ANOMALY"})
    assert threshold == 0.9
