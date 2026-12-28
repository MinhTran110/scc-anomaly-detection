"""Production hardening tests: SCC_ENV=production gate and Role-Based API-Key RBAC."""
from __future__ import annotations

from fastapi.testclient import TestClient

from anomaly_detection_python.pipeline_runtime import PipelineRuntime
from api.fastapi_app import app, set_runtime


def _client(tmp_path):
    rt = PipelineRuntime(db_path=tmp_path / "hardening.sqlite3", auto_seed=True)
    set_runtime(rt)
    return TestClient(app), rt


def test_production_env_blocks_simulation_and_advertises_flags(tmp_path, monkeypatch):
    monkeypatch.setenv("SCC_ENV", "production")
    monkeypatch.setenv("SCC_AUTH_REQUIRED", "false")
    client, rt = _client(tmp_path)
    try:
        h = client.get("/api/v1/health")
        assert h.status_code == 200
        hdata = h.json()["data"]
        assert hdata["env"] == "production"
        assert hdata["simulation_enabled"] is False
        assert hdata["auth_required"] is False

        sim = client.post("/api/v1/pipeline/simulate", json={"scenario": "normal"})
        assert sim.status_code == 403
        assert "SCC_ENV=production" in sim.json()["detail"]
    finally:
        rt.close()


def test_rbac_enforces_401_403_and_role_separation(tmp_path, monkeypatch):
    monkeypatch.setenv("SCC_ENV", "staging")
    monkeypatch.setenv("SCC_AUTH_REQUIRED", "true")
    monkeypatch.setenv("SCC_API_KEY_NOC", "noc-secret-123")
    monkeypatch.setenv("SCC_API_KEY_CAMPAIGN", "camp-secret-456")
    monkeypatch.setenv("SCC_API_KEY_ML_ADMIN", "ml-secret-789")
    monkeypatch.setenv("SCC_API_KEY_ADMIN", "admin-master-000")

    client, rt = _client(tmp_path)
    try:
        # Read-only health works and advertises auth_required=True
        h = client.get("/api/v1/health")
        assert h.status_code == 200
        assert h.json()["data"]["auth_required"] is True

        # Unauthenticated write -> 401
        r401 = client.post(
            "/api/v1/campaigns",
            json={"campaign_name": "Blocked Camp", "start_date": "2026-12-28", "status": "draft", "manager_id": 1},
        )
        assert r401.status_code == 401

        # Wrong role (NOC_OPERATOR trying to create a campaign) -> 403
        r403 = client.post(
            "/api/v1/campaigns",
            headers={"X-SCC-API-Key": "noc-secret-123"},
            json={"campaign_name": "Wrong Role Camp", "start_date": "2026-12-28", "status": "draft", "manager_id": 1},
        )
        assert r403.status_code == 403

        # Right role (CAMPAIGN_MANAGER creating a campaign) -> 200
        r200 = client.post(
            "/api/v1/campaigns",
            headers={"X-SCC-API-Key": "camp-secret-456"},
            json={"campaign_name": "Authorized Camp", "start_date": "2026-12-28", "status": "draft", "manager_id": 1},
        )
        assert r200.status_code == 200

        # CAMPAIGN_MANAGER trying to review an incident -> 403
        incs = client.get("/api/v1/incidents").json()["data"]
        assert len(incs) > 0
        inc_id = incs[0]["incident_id"]
        rev403 = client.post(
            f"/api/v1/incidents/{inc_id}/lifecycle",
            headers={"X-SCC-API-Key": "camp-secret-456"},
            json={"action": "ACKNOWLEDGE", "actor": "camp_user"},
        )
        assert rev403.status_code == 403

        # NOC_OPERATOR acknowledging incident -> 200
        rev200 = client.post(
            f"/api/v1/incidents/{inc_id}/lifecycle",
            headers={"X-SCC-API-Key": "noc-secret-123"},
            json={"action": "ACKNOWLEDGE", "actor": "noc_lead"},
        )
        assert rev200.status_code == 200
        assert rev200.json()["data"]["lifecycle_status"] == "ACKNOWLEDGED"

        # NOC_OPERATOR trying ML governance promote -> 403
        gov403 = client.post(
            "/api/v1/governance/adaptation/baseline_v1/decision",
            headers={"X-SCC-API-Key": "noc-secret-123"},
            json={"action": "PROMOTE"},
        )
        assert gov403.status_code == 403

        # ADMIN can access any write endpoint -> 200
        adm200 = client.post(
            f"/api/v1/incidents/{inc_id}/lifecycle",
            headers={"X-SCC-API-Key": "admin-master-000"},
            json={"action": "REOPEN", "actor": "admin_user"},
        )
        assert adm200.status_code == 200
        assert adm200.json()["data"]["lifecycle_status"] == "OPEN"
    finally:
        rt.close()
