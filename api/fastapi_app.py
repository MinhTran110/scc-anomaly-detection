"""FastAPI backend for SCC Outbound Monitoring & Adaptive Anomaly Detection (v2).

Replaces the minimal stdlib HTTP adapter with typed Pydantic contracts,
OpenAPI docs (/docs), NOC incident review feedback, duration/Golden Hour
analytics, Time-Slot ADWIN + Learning Controller governance, and a live
3-stage decoupled pipeline simulator for cross-platform (Windows & Linux)
local development.

Run locally:
    uvicorn api.fastapi_app:app --host 127.0.0.1 --port 8001 --reload
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from api.auth_guard import get_scc_env, is_auth_required, is_simulation_enabled, require_role
from anomaly_detection_python.pipeline_runtime import PipelineRuntime
try:
    from anomaly_detection_python.db_writer import _load_env_file
    _load_env_file()
except Exception:
    pass
try:
    from anomaly_detection_python.postgres_runtime import PostgresRuntimeAdapter
except ImportError:
    PostgresRuntimeAdapter = None


app = FastAPI(
    title="SCC Outbound Monitoring & Adaptive Analytics API",
    version="2.0.0",
    description="Cross-platform FastAPI service backing the React NOC & Governance UI.",
)

allow_origins = [
    origin.strip()
    for origin in os.getenv(
        "API_ALLOW_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_runtime: PipelineRuntime | PostgresRuntimeAdapter | None = None


def get_runtime():
    global _runtime
    if _runtime is None:
        backend = os.getenv("SCC_STORAGE_BACKEND", "auto").lower()
        if backend == "postgres":
            if PostgresRuntimeAdapter is None:
                raise RuntimeError("PostgresRuntimeAdapter unavailable (install psycopg2-binary)")
            _runtime = PostgresRuntimeAdapter()
        elif backend == "auto" and PostgresRuntimeAdapter is not None and (os.getenv("DB1_PASSWORD") or os.getenv("DB_PASSWORD")):
            try:
                _runtime = PostgresRuntimeAdapter()
            except Exception:
                _runtime = PipelineRuntime()
        else:
            _runtime = PipelineRuntime()
    return _runtime


def set_runtime(runtime) -> None:
    """Allow tests to inject an isolated runtime."""
    global _runtime
    _runtime = runtime


def envelope(data, *, source: str = "pipeline_v2_store"):
    return {
        "data": data,
        "meta": {
            "source": source,
            "api_version": "v2-fastapi",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "event_time_field": "start_time",
            "timezone": "UTC",
        },
        "errors": [],
    }


class ReviewRequest(BaseModel):
    review_label: Literal["CONFIRMED", "FALSE_POSITIVE", "INCONCLUSIVE"]
    reviewer: str = Field(default="noc_operator", min_length=1, max_length=100)
    rationale: str = Field(default="", max_length=500)


class IncidentLifecycleRequest(BaseModel):
    action: Literal["ACKNOWLEDGE", "RESOLVE", "REOPEN"]
    actor: str = Field(default="noc_operator", min_length=1, max_length=100)
    note: str = Field(default="", max_length=500)


class SimulateRequest(BaseModel):
    scenario: Literal["normal", "sip_503_outage", "stuck_bot", "traffic_drop", "campaign_shift_h14"] = "normal"
    outage_carrier: Literal["VIETTEL", "VNPT", "MOBIFONE"] = "VIETTEL"
    hour_override: int | None = Field(default=None, ge=8, le=17)
    campaign_id: int | None = Field(default=None, ge=1)


class GovernanceDecisionRequest(BaseModel):
    action: Literal["PROMOTE", "ROLLBACK"]


CampaignStatus = Literal["draft", "running", "paused", "completed", "canceled"]
TargetStatus = Literal["queued", "in_progress", "done", "failed", "declined"]


class CampaignCreateRequest(BaseModel):
    campaign_name: str = Field(..., min_length=2, max_length=200)
    description: str = Field(default="", max_length=1000)
    start_date: str = Field(..., min_length=10, max_length=10)
    end_date: str | None = Field(default=None, max_length=10)
    status: CampaignStatus = "draft"
    manager_id: int = Field(default=1, ge=1)
    created_by: int = Field(default=1, ge=1)


class CampaignUpdateRequest(BaseModel):
    campaign_name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    start_date: str | None = Field(default=None, min_length=10, max_length=10)
    end_date: str | None = Field(default=None, max_length=10)
    status: CampaignStatus | None = None
    manager_id: int | None = Field(default=None, ge=1)


class CampaignTargetsAssignRequest(BaseModel):
    customer_ids: list[int] = Field(..., min_length=1, max_length=200)
    status: TargetStatus = "queued"


class CampaignTargetStatusRequest(BaseModel):
    status: TargetStatus


RangeParam = Literal["15m", "1h", "6h", "24h", "7d", "30d", "all"]


@app.get("/api/v1/health")
def health():
    data = dict(get_runtime().health())
    data["env"] = get_scc_env()
    data["simulation_enabled"] = is_simulation_enabled()
    data["auth_required"] = is_auth_required()
    return envelope(data, source="runtime_health")


@app.get("/api/v1/operations/summary")
def operations_summary(
    range: RangeParam = Query(default="24h"),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    carrier: str | None = Query(default=None),
    error_code: str | None = Query(default=None),
):
    return envelope(get_runtime().summary(range, start=start, end=end, carrier=carrier, error_code=error_code))


@app.get("/api/v1/operations/timeseries")
def operations_timeseries(
    range: RangeParam = Query(default="24h"),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    carrier: str | None = Query(default=None),
    error_code: str | None = Query(default=None),
    campaign_id: int | None = Query(default=None, ge=1),
):
    return envelope(
        get_runtime().timeseries(range, start=start, end=end, carrier=carrier, error_code=error_code, campaign_id=campaign_id)
    )


@app.get("/api/v1/carriers/observations")
def carriers_observations(
    range: RangeParam = Query(default="24h"),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    carrier: str | None = Query(default=None),
    error_code: str | None = Query(default=None),
):
    return envelope(get_runtime().carriers(range, carrier=carrier, start=start, end=end, error_code=error_code))


@app.get("/api/v1/carriers/{carrier}/detail")
def carrier_detail(
    carrier: str,
    range: RangeParam = Query(default="7d"),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
):
    return envelope(get_runtime().carrier_detail(carrier, range_key=range, start=start, end=end))


@app.get("/api/v1/errors/breakdown")
def errors_breakdown(
    range: RangeParam = Query(default="24h"),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    carrier: str | None = Query(default=None),
    error_code: str | None = Query(default=None),
    campaign_id: int | None = Query(default=None, ge=1),
):
    return envelope(
        get_runtime().errors(range, carrier=carrier, error_code=error_code, start=start, end=end, campaign_id=campaign_id),
        source="error_detail",
    )


@app.get("/api/v1/analytics/duration-golden-hour")
def duration_golden_hour(
    range: RangeParam = Query(default="7d"),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    carrier: str | None = Query(default=None),
    error_code: str | None = Query(default=None),
    campaign_id: int | None = Query(default=None, ge=1),
):
    return envelope(
        get_runtime().duration_golden_hour(range, start=start, end=end, carrier=carrier, error_code=error_code, campaign_id=campaign_id),
        source="duration_analytics",
    )


@app.get("/api/v1/analytics/heatmap")
def analytics_heatmap(
    range: RangeParam = Query(default="7d"),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    carrier: str | None = Query(default=None),
    error_code: str | None = Query(default=None),
    campaign_id: int | None = Query(default=None, ge=1),
):
    return envelope(
        get_runtime().analytics_heatmap_and_compare(
            range_key=range, start=start, end=end, carrier=carrier, error_code=error_code, campaign_id=campaign_id
        ),
        source="analytics_heatmap",
    )


@app.get("/api/v1/analytics/business-workbench")
def analytics_business_workbench(
    range: RangeParam = Query(default="7d"),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    carrier: str | None = Query(default=None),
    error_code: str | None = Query(default=None),
    campaign_id: int | None = Query(default=None, ge=1),
):
    return envelope(
        get_runtime().analytics_business_workbench(
            range_key=range,
            start=start,
            end=end,
            carrier=carrier,
            error_code=error_code,
            campaign_id=campaign_id,
        ),
        source="analytics_business_workbench",
    )


@app.get("/api/v1/campaigns")
def list_campaigns(status: str | None = Query(default=None)):
    return envelope(get_runtime().list_campaigns(status=status), source="campaigns")


@app.post("/api/v1/campaigns")
def create_campaign(
    body: CampaignCreateRequest,
    _auth=Depends(require_role("CAMPAIGN_MANAGER")),
):
    try:
        created = get_runtime().create_campaign(
            campaign_name=body.campaign_name,
            description=body.description,
            start_date=body.start_date,
            end_date=body.end_date,
            status=body.status,
            manager_id=body.manager_id,
            created_by=body.created_by,
        )
        return envelope(created, source="campaigns")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/v1/campaigns/{campaign_id}")
def update_campaign(
    campaign_id: int,
    body: CampaignUpdateRequest,
    _auth=Depends(require_role("CAMPAIGN_MANAGER")),
):
    try:
        updated = get_runtime().update_campaign(
            campaign_id,
            campaign_name=body.campaign_name,
            description=body.description,
            start_date=body.start_date,
            end_date=body.end_date,
            status=body.status,
            manager_id=body.manager_id,
        )
        return envelope(updated, source="campaigns")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/campaigns/{campaign_id}")
def get_campaign_detail(campaign_id: int):
    try:
        return envelope(get_runtime().campaign_detail(campaign_id), source="campaigns")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/v1/campaigns/{campaign_id}/targets")
def assign_campaign_targets(
    campaign_id: int,
    body: CampaignTargetsAssignRequest,
    _auth=Depends(require_role("CAMPAIGN_MANAGER")),
):
    try:
        return envelope(
            get_runtime().upsert_campaign_targets(
                campaign_id, customer_ids=body.customer_ids, status=body.status
            ),
            source="campaign_targets",
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/v1/campaigns/{campaign_id}/targets/{customer_id}")
def update_campaign_target(
    campaign_id: int,
    customer_id: int,
    body: CampaignTargetStatusRequest,
    _auth=Depends(require_role("CAMPAIGN_MANAGER")),
):
    try:
        return envelope(
            get_runtime().update_campaign_target_status(campaign_id, customer_id, status=body.status),
            source="campaign_targets",
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/campaigns/reconcile-targets")
def reconcile_all_campaign_targets(_auth=Depends(require_role("CAMPAIGN_MANAGER", "NOC_OPERATOR"))):
    return envelope(get_runtime().reconcile_campaign_targets(), source="campaign_targets")


@app.post("/api/v1/campaigns/{campaign_id}/reconcile-targets")
def reconcile_single_campaign_targets(
    campaign_id: int,
    _auth=Depends(require_role("CAMPAIGN_MANAGER", "NOC_OPERATOR")),
):
    try:
        return envelope(get_runtime().reconcile_campaign_targets(campaign_id), source="campaign_targets")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/v1/anomalies")
def list_anomalies(
    range: RangeParam = Query(default="all"),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    carrier: str | None = Query(default=None),
    error_code: str | None = Query(default=None),
    detector: str | None = Query(default=None),
    classification: str | None = Query(default=None),
    review_label: str | None = Query(default=None),
    limit: int = Query(default=150, ge=1, le=500),
):
    return envelope(
        get_runtime().list_anomalies(
            range_key=range,
            start=start,
            end=end,
            carrier=carrier,
            error_code=error_code,
            detector=detector,
            classification=classification,
            review_label=review_label,
            limit=limit,
        ),
        source="anomalies",
    )


@app.get("/api/v1/anomalies/early-shadow")
def early_shadow_anomalies(
    window_minutes: int | None = Query(default=None),
    limit: int = Query(default=150, ge=1, le=500),
):
    return envelope(
        get_runtime().early_shadow_overview(window_minutes=window_minutes, limit=limit),
        source="early_shadow_1m_5m_15m",
    )


@app.post("/api/v1/anomalies/early-shadow/run")
def trigger_early_shadow_run(_auth=Depends(require_role("NOC_OPERATOR", "ML_ADMIN"))):
    return envelope(get_runtime().run_early_and_shadow_detection(), source="early_shadow_1m_5m_15m")


@app.get("/api/v1/anomalies/{incident_id}/context")
def anomaly_window_context(incident_id: int):
    try:
        return envelope(get_runtime().anomaly_window_context(incident_id), source="anomaly_15m_context")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/v1/anomalies/{incident_id}/review")
def review_single_anomaly(
    incident_id: int,
    body: ReviewRequest,
    _auth=Depends(require_role("NOC_OPERATOR")),
):
    try:
        updated = get_runtime().submit_anomaly_review(
            incident_id,
            review_label=body.review_label,
            reviewer=body.reviewer,
            rationale=body.rationale,
        )
        return envelope(updated, source="runtime_anomaly_reviews")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/logs")
def query_logs(
    range: RangeParam = Query(default="24h"),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    q: str | None = Query(default=None),
    carrier: str | None = Query(default=None),
    error_code: str | None = Query(default=None),
    result_class: str | None = Query(default=None),
    data_quality: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    return envelope(
        get_runtime().query_logs(
            range_key=range,
            start=start,
            end=end,
            q=q,
            carrier=carrier,
            error_code=error_code,
            result_class=result_class,
            data_quality=data_quality,
            limit=limit,
            offset=offset,
        ),
        source="calls_stream_logs",
    )


@app.get("/api/v1/logs/{call_id}")
def log_detail(call_id: int):
    try:
        return envelope(get_runtime().log_detail(call_id), source="calls_stream_trace")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/v1/incidents")
def list_incidents(
    severity: str | None = Query(default=None),
    review_label: str | None = Query(default=None),
    lifecycle_status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
):
    return envelope(
        get_runtime().list_incidents(
            severity=severity,
            review_label=review_label,
            lifecycle_status=lifecycle_status,
            limit=limit,
        ),
        source="detection_incidents",
    )


@app.get("/api/v1/incidents/{incident_id}")
def incident_detail(incident_id: int):
    try:
        return envelope(get_runtime().incident_detail(incident_id), source="detection_incidents")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/v1/incidents/{incident_id}/lifecycle")
def incident_lifecycle(
    incident_id: int,
    body: IncidentLifecycleRequest,
    _auth=Depends(require_role("NOC_OPERATOR")),
):
    try:
        updated = get_runtime().update_incident_lifecycle(
            incident_id,
            action=body.action,
            actor=body.actor,
            note=body.note,
        )
        return envelope(updated, source="incident_episode_state")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/incidents/{incident_id}/review")
def review_incident(
    incident_id: int,
    body: ReviewRequest,
    _auth=Depends(require_role("NOC_OPERATOR")),
):
    try:
        updated = get_runtime().submit_incident_review(
            incident_id,
            review_label=body.review_label,
            reviewer=body.reviewer,
            rationale=body.rationale,
        )
        return envelope(updated, source="detection_reviews")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/ml/detectors")
def ml_detectors():
    return envelope(get_runtime().ml_detectors_overview(), source="ml_detectors")


@app.get("/api/v1/data-quality")
def data_quality():
    return envelope(get_runtime().data_quality_report(), source="data_quality")


@app.get("/api/v1/system/health")
def system_health():
    return envelope(get_runtime().system_health_matrix(), source="system_health")


@app.get("/api/v1/governance/adaptation")
def governance_adaptation():
    return envelope(get_runtime().adaptation_governance(), source="ad5_governance")


@app.post("/api/v1/governance/adaptation/{version}/decision")
def governance_decision(
    version: str,
    body: GovernanceDecisionRequest,
    _auth=Depends(require_role("ML_ADMIN")),
):
    try:
        res = get_runtime().apply_governance_decision(version, action=body.action)
        return envelope(res, source="ad5_governance")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/pipeline/reconcile")
def pipeline_reconcile():
    return envelope(get_runtime().reconcile_raw_vs_aggregate(), source="reconciliation")


@app.post("/api/v1/pipeline/simulate")
def pipeline_simulate(
    body: SimulateRequest,
    _auth=Depends(require_role("NOC_OPERATOR", "CAMPAIGN_MANAGER")),
):
    """Run one realistic 15-min bucket through Stage 1 -> Stage 2 -> Stage 3 live."""
    if not is_simulation_enabled():
        raise HTTPException(
            status_code=403,
            detail="Simulation endpoint is disabled when SCC_ENV=production",
        )
    rt = get_runtime()
    now = datetime.now(timezone.utc)
    if body.hour_override is not None:
        bucket_start = now.replace(hour=body.hour_override, minute=(now.minute // 15) * 15, second=0, microsecond=0)
    else:
        # Clamp to business hours if testing late at night so detection rules apply realistically.
        hour = now.hour if 8 <= now.hour <= 17 else 14
        bucket_start = now.replace(hour=hour, minute=(now.minute // 15) * 15, second=0, microsecond=0)
    cdrs = rt.generate_bucket_cdrs(
        bucket_start=bucket_start,
        scenario=body.scenario,
        outage_carrier=body.outage_carrier,
        campaign_id=body.campaign_id,
    )
    result = rt.ingest_and_aggregate(cdrs)
    return envelope({"scenario": body.scenario, "generated_cdrs": len(cdrs), **result}, source="pipeline_v2_ingest")
