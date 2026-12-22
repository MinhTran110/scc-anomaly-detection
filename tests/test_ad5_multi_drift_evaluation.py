from scripts.ad5_multi_drift_evaluation import main


def test_multi_drift_evaluation_covers_independent_regimes(tmp_path):
    report = main(str(tmp_path / "multi.json"))
    assert report["scenario_count"] == 6
    assert {row["scenario"] for row in report["scenarios"]} == {
        "failure_rate_regime_shift", "volume_regime_shift",
        "duration_regime_shift", "mixed_regime_shift",
        "recovery_regime_shift", "low_volume_regime_shift",
    }
    assert report["promotion_allowed"] is False
    assert report["model_update"] is False
    assert report["threshold_update"] is False


def test_multi_drift_evaluation_can_show_incremental_value(tmp_path):
    report = main(str(tmp_path / "multi.json"))
    assert any(row["stability"]["incremental_value_mean"] > 0 for row in report["scenarios"])
