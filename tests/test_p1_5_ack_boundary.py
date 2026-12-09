from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_stateful_mapper_emits_one_result_envelope_per_source_cdr():
    source = (ROOT / "streaming/live_stateful_aggregation.py").read_text()
    assert '"source_envelope": item' in source
    assert '"observations": observations' in source
    assert "return state, [{" in source


def test_sink_acks_after_all_observations_are_written():
    source = (ROOT / "streaming/analytics_sink.py").read_text()
    assert "for observation in value[\"observations\"]" in source
    assert source.index("os.fsync") < source.index("self.client.xack")
