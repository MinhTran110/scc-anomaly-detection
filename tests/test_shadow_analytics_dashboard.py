from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_dashboard_exposes_shadow_analytics_without_runtime_promotion():
    source = (ROOT / "anomaly_detection_python/dashboard_monitor.py").read_text()
    assert "render_shadow_analytics" in source
    assert "ad2_temporal_baseline.json" in source
    assert "comparative_detection_audit.json" in source
    assert "ML_IF_ONLY" in source
    assert "OFFLINE_SHADOW_ONLY" in source
