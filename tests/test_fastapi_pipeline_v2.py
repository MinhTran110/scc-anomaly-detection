from datetime import datetime, timezone

from fastapi.testclient import TestClient

from anomaly_detection_python.pipeline_runtime import PipelineRuntime
from api.fastapi_app import app, set_runtime


def _client(tmp_path):
    rt = PipelineRuntime(db_path=tmp_path / "test_runtime.sqlite3", auto_seed=True)
    set_runtime(rt)
    return TestClient(app), rt


def test_fastapi_health_summary_timeseries_and_reconcile(tmp_path):
    client, rt = _client(tmp_path)
    try:
        h = client.get("/api/v1/health")
        assert h.status_code == 200
        hdata = h.json()["data"]
        assert hdata["status"] == "healthy"
        assert hdata["reconciliation"]["status"] == "MATCH"
        assert hdata["reconciliation"]["mismatch_count"] == 0

        s = client.get("/api/v1/operations/summary?range=7d")
        assert s.status_code == 200
        assert s.json()["data"]["calls_total"] > 0

        ts = client.get("/api/v1/operations/timeseries?range=7d")
        assert ts.status_code == 200
        assert len(ts.json()["data"]) > 0

        carriers = client.get("/api/v1/carriers/observations?range=7d")
        assert carriers.status_code == 200
        assert {c["carrier"] for c in carriers.json()["data"]}.issubset({"VIETTEL", "VNPT", "MOBIFONE"})

        errs = client.get("/api/v1/errors/breakdown?range=7d")
        assert errs.status_code == 200
        assert isinstance(errs.json()["data"], list)

        dur = client.get("/api/v1/analytics/duration-golden-hour?range=7d")
        assert dur.status_code == 200
        assert len(dur.json()["data"]["golden_hour"]["top_hours"]) > 0
    finally:
        rt.close()


def test_fastapi_simulate_review_and_governance_promote_rollback(tmp_path):
    client, rt = _client(tmp_path)
    try:
        # 1. Simulate SIP 503 outage through decoupled 3-stage pipeline
        sim = client.post("/api/v1/pipeline/simulate", json={"scenario": "sip_503_outage", "outage_carrier": "VNPT", "hour_override": 11})
        assert sim.status_code == 200
        sdata = sim.json()["data"]
        assert sdata["inserted"] > 0
        assert sdata["reconciliation_mismatches"] == 0
        assert sdata["incidents_detected"] >= 1

        # 2. Verify incident exists and NOC can review it
        incs = client.get("/api/v1/incidents?severity=P1").json()["data"]
        assert len(incs) >= 1
        target_id = incs[0]["incident_id"]
        rev = client.post(
            f"/api/v1/incidents/{target_id}/review",
            json={"review_label": "CONFIRMED", "reviewer": "noc_tester", "rationale": "Confirmed SIP 503"},
        )
        assert rev.status_code == 200
        assert rev.json()["data"]["review_label"] == "CONFIRMED"

        # 3. Governance endpoint reports per-hour ADWIN/Controller & candidate; test promote + rollback
        gov = client.get("/api/v1/governance/adaptation").json()["data"]
        assert gov["active_version"] == "baseline_v1"
        assert len(gov["slot_decisions"]) > 0
        if gov["shadow_candidate"]:
            cand_id = gov["shadow_candidate"]["candidate_id"]
            prom = client.post(f"/api/v1/governance/adaptation/{cand_id}/decision", json={"action": "PROMOTE"})
            assert prom.status_code == 200
            assert prom.json()["data"]["active_version"] == cand_id

            rb = client.post(f"/api/v1/governance/adaptation/{cand_id}/decision", json={"action": "ROLLBACK"})
            assert rb.status_code == 200
            assert rb.json()["data"]["active_version"] == "baseline_v1"
    finally:
        rt.close()


def test_pipeline_runtime_rejects_conflicting_call_id_payload(tmp_path):
    rt = PipelineRuntime(db_path=tmp_path / "conflict.sqlite3", auto_seed=False)
    try:
        rec = {
            "call_id": 999001,
            "start_time": "2027-03-01T10:00:00Z",
            "end_time": "2027-03-01T10:01:00Z",
            "duration": 60,
            "result_code": "ANSWERED",
            "carrier": "VIETTEL",
            "employee_id": 2,
            "campaign_id": 1,
        }
        first = rt.ingest_and_aggregate([rec])
        assert first["inserted"] == 1
        # Exact retry is idempotent
        retry = rt.ingest_and_aggregate([rec])
        assert retry["inserted"] == 0 and retry["duplicates"] == 1
        # Conflicting payload raises ValueError
        bad = {**rec, "result_code": "503_CONGESTION"}
        try:
            rt.ingest_and_aggregate([bad])
        except ValueError as exc:
            assert "Conflicting payload" in str(exc)
        else:
            raise AssertionError("Expected conflicting payload to raise ValueError")
    finally:
        rt.close()


def test_enterprise_observability_endpoints_logs_heatmap_ml_dq_health(tmp_path):
    client, rt = _client(tmp_path)
    try:
        # Logs explorer search + detail trace
        logs = client.get("/api/v1/logs?range=7d&q=carrier:VIETTEL&limit=10")
        assert logs.status_code == 200
        ldata = logs.json()["data"]
        assert ldata["total"] > 0
        assert all(row["carrier"] == "VIETTEL" for row in ldata["items"])
        first_call_id = ldata["items"][0]["call_id"]

        trace = client.get(f"/api/v1/logs/{first_call_id}")
        assert trace.status_code == 200
        tdata = trace.json()["data"]
        assert tdata["raw_cdr"]["call_id"] == first_call_id
        assert len(tdata["processing_timeline"]) == 4

        # Carrier detail
        cdet = client.get("/api/v1/carriers/VIETTEL/detail?range=7d")
        assert cdet.status_code == 200
        assert cdet.json()["data"]["summary"]["carrier"] == "VIETTEL"

        # Heatmap + period comparison
        hm = client.get("/api/v1/analytics/heatmap?range=7d")
        assert hm.status_code == 200
        hmdata = hm.json()["data"]
        assert len(hmdata["heatmap"]["days"]) == 7
        assert "deltas" in hmdata["comparison"]

        # Anomalies separation
        anoms = client.get("/api/v1/anomalies?range=all")
        assert anoms.status_code == 200
        for row in anoms.json()["data"]:
            assert row["classification"] in {"OFFICIAL_BASELINE", "SHADOW_ML", "UNCERTAIN"}

        # ML & Drift 7-detector inventory
        ml = client.get("/api/v1/ml/detectors")
        assert ml.status_code == 200
        names = {d["name"] for d in ml.json()["data"]["detectors"]}
        assert {
            "P1_4_STATIC", "AD2_DYNAMIC", "ML_IF_ONLY", "ML_ENGINE_FULL",
            "HST_RUNTIME_SHADOW", "ADWIN_DRIFT", "LEARNING_CONTROLLER",
        }.issubset(names)

        # Data quality & System health
        dq = client.get("/api/v1/data-quality")
        assert dq.status_code == 200
        assert dq.json()["data"]["reconciliation"]["mismatch_count"] == 0

        sh = client.get("/api/v1/system/health")
        assert sh.status_code == 200
        assert len(sh.json()["data"]["services"]) == 6
    finally:
        rt.close()


def test_da_business_workbench_and_campaigns_crud(tmp_path):
    client, rt = _client(tmp_path)
    try:
        # 1. DA Business Workbench (Golden Hours Matrix, Dispositions, Carrier Trend, Employees)
        wb = client.get("/api/v1/analytics/business-workbench?range=7d")
        assert wb.status_code == 200
        wdata = wb.json()["data"]
        assert wdata["short_call_summary"]["total_calls"] > 0
        assert len(wdata["golden_hours_matrix"]) >= 1
        assert all("golden_score" in h and "tier" in h for h in wdata["golden_hours_matrix"])
        assert len(wdata["disposition_breakdown"]) >= 2
        assert len(wdata["employee_performance"]) >= 5
        assert len(wdata["carrier_trend"]["carriers"]) >= 2

        # 2. Campaigns CRUD + Target assignment + Call linkage
        lst = client.get("/api/v1/campaigns")
        assert lst.status_code == 200
        assert len(lst.json()["data"]["campaigns"]) >= 3

        created = client.post(
            "/api/v1/campaigns",
            json={
                "campaign_name": "Q1 VIP Renewal Wave D",
                "description": "High-value renewal outreach",
                "start_date": "2026-12-28",
                "end_date": "2027-01-15",
                "status": "draft",
                "manager_id": 1,
                "created_by": 1,
            },
        )
        assert created.status_code == 200
        new_cid = created.json()["data"]["campaign_id"]

        upd = client.patch(f"/api/v1/campaigns/{new_cid}", json={"status": "running"})
        assert upd.status_code == 200
        assert upd.json()["data"]["status"] == "running"

        assign = client.post(f"/api/v1/campaigns/{new_cid}/targets", json={"customer_ids": [1, 2, 3], "status": "queued"})
        assert assign.status_code == 200
        assert assign.json()["data"]["assigned"] == 3

        tupd = client.patch(f"/api/v1/campaigns/{new_cid}/targets/1", json={"status": "done"})
        assert tupd.status_code == 200
        assert tupd.json()["data"]["status"] == "done"

        # Simulate CDR batch linked directly to new campaign & reconcile target statuses
        sim = client.post("/api/v1/pipeline/simulate", json={"scenario": "normal", "campaign_id": new_cid})
        assert sim.status_code == 200
        assert sim.json()["data"]["inserted"] > 0

        rec = client.post(f"/api/v1/campaigns/{new_cid}/reconcile-targets")
        assert rec.status_code == 200
        rdata = rec.json()["data"]
        assert "distribution" in rdata
        assert sum(rdata["distribution"].values()) == 3

        det = client.get(f"/api/v1/campaigns/{new_cid}")
        assert det.status_code == 200
        ddata = det.json()["data"]
        assert ddata["campaign"]["calls_total"] > 0
        assert len(ddata["targets"]) == 3
        assert len(ddata["recent_calls"]) > 0
    finally:
        rt.close()
