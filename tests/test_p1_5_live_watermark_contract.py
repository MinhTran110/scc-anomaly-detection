from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_live_aggregator_has_distinct_watermark_classifications():
    source = (ROOT / "streaming/live_stateful_aggregation.py").read_text()
    for marker in ("PROVISIONAL", "FINALIZED", "CORRECTION", "TOO_LATE", "LATE_CORRECTION", "arrival_lag_seconds"):
        assert marker in source
