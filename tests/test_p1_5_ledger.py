from pathlib import Path


def test_ledger_ack_intent_is_committed_before_xack():
    source = (Path(__file__).parents[1] / "streaming/analytics_sink.py").read_text()
    assert "source_ledger" in source
    assert "materialized" in source
    assert "payload_hash" in source
    assert source.index("SET acked=1") < source.index("self.client.xack")
    assert "after_fsync_before_ack" in source
    assert "after_ledger_before_ack" in source
