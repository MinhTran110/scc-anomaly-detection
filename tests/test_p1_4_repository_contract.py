from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_repository_uses_database_idempotency_and_no_delivery_side_effects():
    source = (ROOT / "anomaly_detection_python/p1_4_repository.py").read_text()
    assert "ON CONFLICT (incident_key)" in source
    assert "ON CONFLICT (idempotency_key)" in source
    assert "ON CONFLICT (state_key)" in source
    assert "ON CONFLICT (alert_key)" in source
    assert "telegram" not in source.lower()
    assert "requests" not in source.lower()


def test_migration_foreign_key_points_to_hardening_incidents():
    migration = (ROOT / "migrations/008_shadow_state_alert_latency.sql").read_text()
    assert "REFERENCES public.detection_incidents(incident_id)" in migration
