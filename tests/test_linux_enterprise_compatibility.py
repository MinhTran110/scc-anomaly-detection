from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_enterprise_override_is_opt_in_and_uses_canonical_api_network_service():
    compose = (ROOT / "docker-compose.enterprise-linux.yml").read_text()
    nginx = (ROOT / "frontend_enterprise_linux/nginx.conf").read_text()
    assert "enterprise_frontend" in compose
    assert '127.0.0.1:5176:80' in compose
    assert "scc_api:8001" in nginx
    assert "fastapi_v2" not in nginx


def test_compatibility_api_exposes_read_only_routes_and_no_v2_write_routes():
    source = (ROOT / "api/read_only_api.py").read_text()
    for route in (
        '"/api/v1/anomalies"',
        '"/api/v1/logs"',
        '"/api/v1/data-quality"',
        '"/api/v1/system/health"',
        '"/api/v1/ml/detectors"',
        '"/api/v1/analytics/heatmap"',
        '"/api/v1/analytics/duration-golden-hour"',
    ):
        assert route in source
    assert '"/api/v1/pipeline/simulate"' not in source
    assert '"/api/v1/governance/adaptation' not in source


def test_compatibility_documentation_preserves_canonical_boundaries():
    doc = (ROOT / "docs/ENTERPRISE_LINUX_COMPATIBILITY.md").read_text()
    assert "5176" in doc
    assert "scc_api:8001" in doc
    assert "011_cleanup_duplicate_fks.sql" in doc
    assert "not\nrun" in doc
    assert "HST/ADWIN/AD-5 remain" in doc
