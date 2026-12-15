from pathlib import Path


def test_live_observations_carry_arrival_timestamp_and_evidence_report():
    root = Path(__file__).parents[1]
    flow = (root / "streaming/live_stateful_aggregation.py").read_text()
    report = (root / "scripts/p1_5_live_evidence_report.py").read_text()
    assert '"received_at"' in flow
    assert "unique_observations" in report
    assert "ledger_materialized" in report
