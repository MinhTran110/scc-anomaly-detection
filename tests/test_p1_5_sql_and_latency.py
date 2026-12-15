from pathlib import Path


def test_reconciliation_exposes_raw_baseline_function():
    source = (Path(__file__).parents[1] / "streaming/reconciliation.py").read_text()
    assert "compare_raw_to_observations" in source
    assert "expected_observations(records)" in source


def test_latency_report_has_required_percentiles():
    source = (Path(__file__).parents[1] / "scripts/p1_5_live_latency_report.py").read_text()
    assert '"p50"' in source and '"p95"' in source and '"p99"' in source
    assert "negative_receive_delay" in source
