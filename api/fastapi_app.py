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

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from anomaly_detection_python.pipeline_runtime import PipelineRuntime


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

_runtime: PipelineRuntime | None = None


def get_runtime() -> PipelineRuntime:
    global _runtime
    if _runtime is None:
        _runtime = PipelineRuntime()
    return _runtime


def set_runtime(runtime: PipelineRuntime) -> None:
    """Allow tests to inject an isolated temporary SQLite runtime."""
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


class SimulateRequest(BaseModel):
    scenario: Literal["normal", "sip_503_outage", "stuck_bot", "traffic_drop", "campaign_shift_h14"] = "normal"
    outage_carrier: Literal["VIETTEL", "VNPT", "MOBIFONE"] = "VIETTEL"
    hour_override: int | None = Field(default=None, ge=8, le=17)


class GovernanceDecisionRequest(BaseModel):
    action: Literal["PROMOTE", "ROLLBACK"]


@app.get("/api/v1/health")
def health():
    return envelope(get_runtime().health(), source="runtime_health")


@app.get("/api/v1/operations/summary")
def operations_summary(range: Literal["24h", "7d", "all"] = Query(default="24h")):
    return envelope(get_runtime().summary(range))


@app.get("/api/v1/operations/timeseries")
def operations_timeseries(range: Literal["24h", "7d", "all"] = Query(default="24h")):
    return envelope(get_runtime().timeseries(range))


@app.get("/api/v1/carriers/observations")
def carriers_observations(
    range: Literal["24h", "7d", "all"] = Query(default="24h"),
    carrier: str | None = Query(default=None),
):
    return envelope(get_runtime().carriers(range, carrier=carrier))


@app.get("/api/v1/errors/breakdown")
def errors_breakdown(
    range: Literal["24h", "7d", "all"] = Query(default="24h"),
    carrier: str | None = Query(default=None),
    error_code: str | None = Query(default=None),
):
    return envelope(get_runtime().errors(range, carrier=carrier, error_code=error_code), source="error_detail")


@app.get("/api/v1/analytics/duration-golden-hour")
def duration_golden_hour(range: Literal["24h", "7d", "all"] = Query(default="7d")):
    return envelope(get_runtime().duration_golden_hour(range), source="duration_analytics")


@app.get("/api/v1/incidents")
def list_incidents(
    severity: str | None = Query(default=None),
    review_label: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
):
    return envelope(
        get_runtime().list_incidents(severity=severity, review_label=review_label, limit=limit),
        source="detection_incidents",
    )


@app.post("/api/v1/incidents/{incident_id}/review")
def review_incident(incident_id: int, body: ReviewRequest):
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


@app.get("/api/v1/governance/adaptation")
def governance_adaptation():
    return envelope(get_runtime().adaptation_governance(), source="ad5_governance")


@app.post("/api/v1/governance/adaptation/{version}/decision")
def governance_decision(version: str, body: GovernanceDecisionRequest):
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
def pipeline_simulate(body: SimulateRequest):
    """Run one realistic 15-min bucket through Stage 1 -> Stage 2 -> Stage 3 live."""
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
    )
    result = rt.ingest_and_aggregate(cdrs)
    return envelope({"scenario": body.scenario, "generated_cdrs": len(cdrs), **result}, source="pipeline_v2_ingest")
