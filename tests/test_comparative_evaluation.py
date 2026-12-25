from anomaly_detection_python.comparative_evaluation import artifact_compatibility, compare_paths, inspect_isolation_forest_artifact


def test_ml_is_blocked_when_training_contract_does_not_match_artifact():
    result = artifact_compatibility(model_features=11, scaler_features=11, training_features=12)
    assert result["status"] == "UNAVAILABLE"
    assert result["checks"]["training_matches_serving"] is False


def test_paths_share_same_rows_and_ml_gate_does_not_hide_other_paths():
    rows = [
        {"ground_truth": "NORMAL", "p1_4_candidate": False, "ad2_candidate": False, "ml_candidate": True, "hst_candidate": False},
        {"ground_truth": "ANOMALY", "p1_4_candidate": False, "ad2_candidate": True, "ml_candidate": True, "hst_candidate": True},
    ]
    report = compare_paths(rows, ml_compatibility={"status": "UNAVAILABLE"})
    assert report["paths"]["ad2"]["recall"] == 1.0
    assert report["paths"]["ml"]["status"] == "UNAVAILABLE"
    assert report["paths"]["hst"]["precision"] == 1.0


def test_artifact_inspection_records_isolation_forest_metadata(tmp_path):
    import joblib
    from sklearn.ensemble import IsolationForest
    model_path = tmp_path / "if.joblib"
    joblib.dump(IsolationForest(n_estimators=3, contamination=0.1, random_state=7).fit([[0], [1], [2]]), model_path)
    result = inspect_isolation_forest_artifact(str(model_path))
    assert result["n_features_in"] == 1
    assert result["contamination"] == 0.1
    assert len(result["model_sha256"]) == 64
