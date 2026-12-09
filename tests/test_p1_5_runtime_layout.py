from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_bytewax_runtime_isolated_from_main_requirements():
    main = (ROOT / "requirements.txt").read_text()
    isolated = (ROOT / "requirements-bytewax.txt").read_text()
    assert "bytewax" not in main.lower()
    assert "bytewax==0.21.1" in isolated
    assert "redis==5.0.3" in isolated


def test_compose_bytewax_is_opt_in_and_uses_existing_redis():
    compose = (ROOT / "docker-compose.yml").read_text()
    assert "container_name: scc_bytewax" in compose
    assert "dockerfile: Dockerfile.bytewax" in compose
    assert "- p1_5" in compose
    assert "REDIS_HOST: redis" in compose
    assert "bytewax_shadow_v1" in compose


def test_smoke_flow_does_not_reference_operational_sinks():
    source = (ROOT / "streaming/smoke_flow.py").read_text()
    assert "TestingSource" in source
    assert "redis.Redis" not in source
    assert "psycopg" not in source
