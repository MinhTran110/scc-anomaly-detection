from pathlib import Path


def test_real_redis_runner_is_opt_in_and_isolated():
    source = (Path(__file__).parents[1] / "scripts/p1_5_real_redis_integration.py").read_text()
    assert "p1_5_real_integration_stream" in source
    assert "p1_5_real_integration_v1" in source
    assert "scc_call_stream" not in source
    assert "scc_aggregator_group" not in source
    assert "scenario_happy_duplicate_late" in source
    assert "scenario_reclaim" in source
