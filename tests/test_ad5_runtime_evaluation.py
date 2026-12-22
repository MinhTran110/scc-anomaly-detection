from scripts.ad5_evaluate_runtime_candidates import current_p1_4_reference


def test_controlled_evaluation_reference_does_not_change_production_model():
    assert current_p1_4_reference({"technical_failure_rate": 0.35, "calls_total": 400}) is True
    assert current_p1_4_reference({"technical_failure_rate": 0.02, "calls_total": 100}) is False
