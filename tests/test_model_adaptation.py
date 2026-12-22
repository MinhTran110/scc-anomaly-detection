from anomaly_detection_python.model_adaptation import build_candidate, evaluate_candidate


def _current(row):
    return float(row["technical_failure_rate"]) >= 0.30


def test_candidate_is_built_from_bounded_window_and_stays_shadow_only():
    rows = [{"technical_failure_rate": value} for value in [0.02, 0.03, 0.02, 0.04]]
    candidate = build_candidate(rows, window_size=3)
    assert candidate.window_size == 3
    assert candidate.parent_model == "P1_4_STATIC"
    assert candidate.mode == "SHADOW_ONLY"


def test_candidate_evaluation_does_not_promote_model():
    adaptation = [{"technical_failure_rate": value} for value in [0.02, 0.03, 0.02, 0.04]]
    candidate = build_candidate(adaptation)
    holdout = [
        {"technical_failure_rate": 0.02, "label": False},
        {"technical_failure_rate": 0.04, "label": False},
        {"technical_failure_rate": 0.35, "label": True},
        {"technical_failure_rate": 0.40, "label": True},
    ]
    result = evaluate_candidate(candidate, holdout, current_predictor=_current)
    assert result.mode == "SHADOW_ONLY"
    assert result.accepted is False
    assert result.recommendation in {"ACCEPT_CANDIDATE", "REJECT_CANDIDATE"}
    assert result.current.rows == result.candidate.rows == 4


def test_evaluation_requires_labels_and_equal_prediction_contract():
    candidate = build_candidate([{"technical_failure_rate": 0.1}, {"technical_failure_rate": 0.2}])
    try:
        evaluate_candidate(candidate, [{"technical_failure_rate": 0.2}], current_predictor=_current)
    except KeyError:
        pass
    else:
        raise AssertionError("unlabeled holdout must be rejected")
