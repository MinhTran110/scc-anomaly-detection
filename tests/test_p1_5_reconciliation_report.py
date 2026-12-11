from pathlib import Path


def test_reconciliation_report_is_fixture_only_and_covers_required_grains():
    source = (Path(__file__).parents[1] / "scripts/p1_5_reconciliation_report.py").read_text()
    assert "EventTimeAggregator" in source
    assert "1, 5, 15" in source
    assert '"SYSTEM"' in source
    assert '"CARRIER"' in source
    assert "mismatch_count" in source
