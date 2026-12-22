from scripts.ad5_drift_evaluation import main


def test_ad5_drift_protocol_is_available_without_updates(tmp_path):
    report = main(str(tmp_path / "ad5.json"))
    assert report["status"] == "PASS"
    assert report["drift_signal_rows"] >= 0
    assert report["controller_decision"]["model_update"] is False
    assert report["controller_decision"]["threshold_update"] is False
