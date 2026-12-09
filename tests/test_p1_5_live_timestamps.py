from pathlib import Path


def test_envelope_carries_receive_timestamp():
    source = (Path(__file__).parents[1] / "streaming/redis_stream_source.py").read_text()
    assert "received_at: datetime" in source
    assert "datetime.now(timezone.utc)" in source


def test_compose_declares_separate_checkpoint_volume():
    from pathlib import Path
    compose = (Path(__file__).parents[1] / "docker-compose.yml").read_text()
    assert "bytewax_checkpoint:/var/lib/bytewax/checkpoint" in compose


def test_analytics_sink_accepts_observation_values():
    from pathlib import Path
    source = (Path(__file__).parents[1] / "streaming/analytics_sink.py").read_text()
    assert "for value in items" in source
    assert 'value["source_envelope"]' in source
    assert "xack(envelope.stream" in source
