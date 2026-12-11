from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_source_uses_dedicated_group_and_pending_recovery():
    source = (ROOT / "streaming/redis_stream_source.py").read_text()
    assert "xreadgroup" in source
    assert 'self.stream: "0"' in source
    assert 'self.stream: ">"' in source
    assert "bytewax_shadow_v1" in source
    assert "deserialize_cdr" in source


def test_sink_fsyncs_before_ack():
    sink = (ROOT / "streaming/jsonl_sink.py").read_text()
    assert "os.fsync" in sink
    assert sink.index("os.fsync") < sink.index("xack")
    assert "received_at" in sink
    assert "output_written_at" in sink


def test_live_flow_is_separate_from_default_smoke_flow():
    compose = (ROOT / "Dockerfile.bytewax").read_text()
    flow = (ROOT / "streaming/redis_shadow_flow.py").read_text()
    assert "smoke_flow" in compose
    assert "redis-shadow-source" in flow
    assert "JSONLAckSink" in flow


def test_resume_starts_with_pending_recovery_check():
    source = (ROOT / "streaming/redis_stream_source.py").read_text()
    assert "partition._pending_checked = False" in source
    assert "fresh process must inspect/reclaim" in source
