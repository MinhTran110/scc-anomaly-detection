import json

from scripts.dde3_event_time_acceptance import main


def test_dde3_acceptance_report(tmp_path):
    report = main(str(tmp_path / "dde3.json"))
    assert report["status"] == "PASS"
    assert report["reconciliation_mismatches"] == 0
    assert set(report["observation_counts_by_window"]) == {1, 5, 15}
    assert "CARRIER" in report["scopes"]
    assert "ERROR_CODE" in report["scopes"]
    assert report["finalized_observations"] > 0
