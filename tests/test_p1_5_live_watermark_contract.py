from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_live_aggregator_has_configurable_watermark_and_lateness():
    source = (ROOT / "streaming/live_stateful_aggregation.py").read_text()
    assert "BYTEWAX_WATERMARK_LAG_SECONDS" in source
    assert "BYTEWAX_ALLOWED_LATENESS_SECONDS" in source
    assert '"watermark"' in source
    assert '"TOO_LATE_EVENT"' in source
    assert "finalized" in source
