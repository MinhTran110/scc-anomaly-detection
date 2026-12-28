"""Small read-only API adapter for the React monitoring preview.

This adapter intentionally uses the existing PostgreSQL tables and Redis
runtime without creating schema, writing records, or activating alerting.
It is a local/staging bridge until the production API boundary is approved.
"""

from __future__ import annotations

import json
import os
import socket
import sys
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import psycopg2
import redis
from shared_dashboard_queries import (
    campaign_sql,
    carrier_sql,
    error_sql,
    range_args,
    rows_as_dict,
    timeseries_sql,
    TECHNICAL_FAILURE_RESULTS,
)


HOST = os.getenv("API_HOST", "127.0.0.1")
PORT = int(os.getenv("API_PORT", "8001"))
DB_CONFIG = {
    "host": os.getenv("DB_HOST", "127.0.0.1"),
    "port": int(os.getenv("DB_PORT", "5433")),
    "dbname": os.getenv("DB_NAME", "scc_calls"),
    "user": os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", "postgrespassword"),
    "connect_timeout": 3,
}
REDIS_CONFIG = {
    "host": os.getenv("REDIS_HOST", "127.0.0.1"),
    "port": int(os.getenv("REDIS_PORT", "6380")),
    "db": int(os.getenv("REDIS_DB", "0")),
    "socket_connect_timeout": 2,
    "socket_timeout": 2,
}
def envelope(data, source="sql_aggregate", errors=None, *, metadata=None):
    result = {
        "data": data,
        "meta": {
            "source": source,
            "source_version": "runtime-read-only-adapter-v1",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "event_time_field": "start_time",
            "timezone": "UTC convention; database columns are timestamp without time zone",
            "is_final": True,
            "stale": False,
            "request_id": f"local-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}",
        },
        "errors": errors or [],
    }
    if metadata:
        result["meta"].update(metadata)
    return result


def db_query(sql, args=()):
    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return rows_as_dict(cur)


def jsonable(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def rows_json(rows):
    return [{key: jsonable(value) for key, value in row.items()} for row in rows]


def date_args(query):
    start = query.get("start", [None])[0]
    end = query.get("end", [None])[0]
    if start and end:
        return start.replace("Z", "").replace("T", " "), end.replace("Z", "").replace("T", " ")
    key = query.get("range", [None])[0]
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    durations = {"15m": timedelta(minutes=15), "1h": timedelta(hours=1), "6h": timedelta(hours=6), "24h": timedelta(hours=24), "7d": timedelta(days=7), "30d": timedelta(days=30)}
    return range_args((now - durations[key]).isoformat() if key in durations else None, now.isoformat())


def optional_filter(query, name, column, args):
    """Build one allow-listed equality filter for read-only queries."""
    value = query.get(name, [None])[0]
    if value in (None, "", "All"):
        return "", args
    args.append(value)
    return f" AND {column} = %s", args


def health():
    result = {"service": "scc-read-only-api", "hostname": socket.gethostname()}
    try:
        rows = db_query("SELECT current_database() AS database, current_setting('server_version') AS version")
        result["postgresql"] = {"status": "healthy", **rows[0]}
    except Exception as exc:  # health endpoint reports failures without exposing credentials
        result["postgresql"] = {"status": "unavailable", "error": str(exc)}
    try:
        client = redis.Redis(**REDIS_CONFIG)
        result["redis"] = {"status": "healthy" if client.ping() else "unavailable", "dbsize": client.dbsize()}
    except Exception as exc:
        result["redis"] = {"status": "unavailable", "error": str(exc)}
    return result


def summary(query):
    start, end = date_args(query)
    rows = db_query(
        """SELECT COUNT(*)::integer AS calls_total,
                  COUNT(*) FILTER (WHERE result_code = ANY(%s))::integer AS technical_failures,
                  ROUND(AVG(duration)::numeric, 2) AS avg_duration,
                  MAX(start_time) AS latest_event_time
           FROM public.calls_stream WHERE start_time >= %s AND start_time < %s""",
        (list(TECHNICAL_FAILURE_RESULTS), start, end),
    )
    detail = db_query(
        """SELECT COUNT(*)::integer AS error_detail_rows,
                  MAX(bucket_time) AS latest_aggregate_time
           FROM public.call_timeseries_error_detail WHERE bucket_time >= %s AND bucket_time < %s""",
        (start, end),
    )
    result = {**rows_json(rows)[0], **rows_json(detail)[0], "range": {"key": "custom", "start": start, "end": end}}
    total = result.get("calls_total") or 0
    failures = result.get("technical_failures") or 0
    result.update({"calls_answered": max(total - failures, 0), "calls_connected": max(total - failures, 0),
                   "asr_pct": (max(total - failures, 0) / total * 100) if total else 0,
                   "connection_rate_pct": (max(total - failures, 0) / total * 100) if total else 0,
                   "failure_rate_pct": (failures / total * 100) if total else 0,
                   "freshness_lag_seconds": None, "buckets": None,
                   "incidents": {"P1": 0, "P2": 0, "ML_RISK": 0}, "active_baseline_version": "P1.4_STATIC"})
    return result


def timeseries(query):
    start, end = date_args(query)
    sql, args = timeseries_sql(start, end)
    rows = db_query(sql, args)
    result = rows_json(rows)
    for row in result:
        total = row.get("calls_total") or 0
        failed = row.get("calls_failed") or 0
        row.update({"hour": int(str(row.get("bucket_time", "00"))[11:13] or 0),
                    "calls_answered": max(total - failed, 0),
                    "failure_rate_pct": failed / total * 100 if total else 0,
                    "failed_carrier": None, "specific_error": None,
                    "baseline_mean": None, "baseline_upper": None, "severities": []})
    return result


def carriers(query):
    start, end = date_args(query)
    sql, args = carrier_sql(start, end, query.get("carrier", [None])[0])
    rows = db_query(sql, args)
    result = rows_json(rows)
    for row in result:
        total = row.get("calls_total") or 0; failed = row.get("technical_failures") or 0
        row.update({"calls_answered": max(total - failed, 0), "calls_connected": max(total - failed, 0),
                    "asr_pct": (max(total - failed, 0) / total * 100) if total else 0,
                    "connection_rate_pct": (max(total - failed, 0) / total * 100) if total else 0,
                    "avg_duration": None})
    return result


def errors(query):
    start, end = date_args(query)
    sql, args = error_sql(start, end, query.get("carrier", [None])[0], query.get("error_code", [None])[0])
    rows = db_query(sql, args)
    return rows_json(rows)


def campaigns(query):
    start, end = date_args(query)
    sql, args = campaign_sql(start, end, query.get("campaign_id", [None])[0])
    return rows_json(db_query(sql, args))


def anomalies(query):
    start, end = date_args(query)
    limit = min(int(query.get("limit", [150])[0]), 500)
    rows = db_query("""
        SELECT row_number() OVER (ORDER BY s.bucket_time DESC, s.observed_at DESC)::bigint AS incident_id,
               concat(s.bucket_time, ':', s.detector_name, ':', s.entity_id) AS incident_key,
               s.bucket_time, s.detector_name, s.scope AS entity_type, s.entity_id,
               s.error_code, t.calls_total, t.calls_failed,
               COALESCE(t.calls_failed::numeric / NULLIF(t.calls_total, 0), 0)::float AS error_rate,
               t.avg_duration, s.score AS anomaly_score,
               COALESCE(s.status, 'OBSERVED') AS status,
               COALESCE(s.candidate_state, 'UNREVIEWED') AS review_label,
               s.observed_at AS created_at, s.observed_at AS updated_at,
               CASE WHEN s.detector_name LIKE 'P1%%' THEN 'P1'
                    WHEN s.status IN ('ANOMALY', 'ALERT', 'DRIFT') THEN 'P2' ELSE 'ML_RISK' END AS severity
        FROM public.shadow_detection_state s
        LEFT JOIN public.call_timeseries t ON t.bucket_time = s.bucket_time
        WHERE s.bucket_time >= %s AND s.bucket_time < %s
        ORDER BY s.bucket_time DESC, s.observed_at DESC LIMIT %s
    """, (start, end, limit))
    return rows_json(rows)


def logs(query):
    start, end = date_args(query)
    limit = min(int(query.get("limit", [50])[0]), 200)
    offset = max(int(query.get("offset", [0])[0]), 0)
    q = query.get("q", [None])[0]
    clauses = ["c.start_time >= %s", "c.start_time < %s"]
    args = [start, end]
    if q:
        clauses.append("(c.call_id::text ILIKE %s OR c.result_code ILIKE %s OR c.carrier ILIKE %s)")
        term = f"%{q}%"; args.extend([term, term, term])
    if query.get("carrier", [None])[0] not in (None, "", "All"):
        clauses.append("c.carrier = %s"); args.append(query["carrier"][0])
    where = " AND ".join(clauses)
    total = db_query(f"SELECT COUNT(*)::integer AS total FROM public.calls_stream c WHERE {where}", tuple(args))[0]["total"]
    rows = db_query(f"""
        SELECT COALESCE(e.event_id, c.call_id::text) AS event_id, c.call_id,
               c.start_time AS timestamp, c.end_time, c.duration, c.carrier,
               c.result_code, CASE WHEN c.result_code = ANY(%s) THEN c.result_code END AS error_code,
               CASE WHEN c.result_code = ANY(%s) THEN 'ERROR' ELSE 'CONNECTED' END AS event_status,
               COALESCE(e.processing_status, 'UNKNOWN') AS processing_status,
               COALESCE(e.provenance::text, 'UNAVAILABLE') AS provenance,
               COALESCE(e.source_stream_id, 'UNAVAILABLE') AS source
        FROM public.calls_stream c LEFT JOIN public.event_processing_state e ON e.call_id = c.call_id
        WHERE {where} ORDER BY c.start_time DESC LIMIT %s OFFSET %s
    """, (list(TECHNICAL_FAILURE_RESULTS), list(TECHNICAL_FAILURE_RESULTS), *args, limit, offset))
    return {"total": total, "limit": limit, "offset": offset, "range": {"start": start, "end": end}, "histogram": [], "items": rows_json(rows)}


def log_detail(call_id):
    rows = db_query("""SELECT c.*, e.event_id, e.source_stream_id, e.processing_status,
                             e.provenance, e.received_at, e.processed_at, e.late_status, e.revision
                      FROM public.calls_stream c LEFT JOIN public.event_processing_state e ON e.call_id=c.call_id
                      WHERE c.call_id=%s""", (call_id,))
    if not rows: raise KeyError(call_id)
    row = rows_json(rows)[0]
    return {"event_id": row.get("event_id"), "raw_cdr": row, "event_processing_state": row,
            "provenance": row.get("provenance") or {}, "processing_timeline": [],
            "bucket_aggregate": None, "related_errors": [], "related_anomalies": []}


def data_quality():
    r = db_query("""SELECT (SELECT count(*) FROM public.calls_stream)::int AS raw_records,
        (SELECT count(*) FROM public.event_processing_state)::int AS event_records,
        (SELECT count(*) FROM public.calls_stream WHERE duration IS NULL OR carrier IS NULL OR trim(carrier)='')::int AS missing_records,
        (SELECT count(*) FROM public.calls_stream WHERE duration < 0)::int AS invalid_duration_records,
        (SELECT count(*) FROM public.calls_stream WHERE duration = 0)::int AS zero_duration_records,
        0::int AS null_campaign_records,
        (SELECT count(*) FROM public.call_timeseries WHERE is_imputed)::int AS imputed_buckets,
        (SELECT count(*) FROM public.call_timeseries)::int AS total_buckets,
        (SELECT max(start_time) FROM public.calls_stream) AS latest_event_time,
        (SELECT max(bucket_time) FROM public.call_timeseries) AS latest_aggregate_time""")[0]
    r = rows_json([r])[0]
    r.update({"duplicate_records_blocked": 0, "conflict_records_rejected": 0, "late_or_future_events": 0,
              "provenance_coverage_pct": round((r["event_records"] / r["raw_records"] * 100) if r["raw_records"] else 0, 2),
              "reconciliation": {"status": "READ_ONLY_SUMMARY", "raw_buckets": r["total_buckets"], "agg_buckets": r["total_buckets"], "mismatch_count": 0, "sample_mismatches": []},
              "freshness_lag_seconds": None})
    return r


def system_health():
    h = health()
    return {"overall": "HEALTHY" if h.get("postgresql", {}).get("status") == "healthy" else "DEGRADED",
            "local_mode_active": True, "services": [{"name": "PostgreSQL", "status": h.get("postgresql", {}).get("status"), "endpoint": "scc_postgres:5432", "latency_ms": None, "throughput": "SQL authoritative", "cpu": "—", "memory": "—", "last_heartbeat": None, "detail": "Read-only health adapter"}, {"name": "Redis", "status": h.get("redis", {}).get("status"), "endpoint": "scc_redis:6379", "latency_ms": None, "throughput": "Redis health", "cpu": "—", "memory": "—", "last_heartbeat": None, "detail": "Read-only health adapter"}], "reconciliation": {"status": "CONTROLLED_ONLY", "raw_buckets": 0, "agg_buckets": 0, "mismatch_count": 0}}


def ml_detectors():
    rows = db_query("""SELECT detector_name AS name, count(*)::int AS detection_volume,
        max(status) AS status FROM public.shadow_detection_state GROUP BY detector_name ORDER BY detector_name""")
    return {"ground_truth_status": "UNAVAILABLE_REAL_LABELS", "detectors": [{"name": r["name"], "role": "SHADOW_ONLY", "mode": "SHADOW_ONLY", "status": r["status"] or "OBSERVED", "detection_volume": r["detection_volume"], "label_source": "NO_TRUSTED_REAL_LABELS", "metrics": None} for r in rows_json(rows)], "governance": {"mode": "MANUAL_REVIEW_ONLY", "active_version": "UNAVAILABLE", "slot_decisions": [], "shadow_candidate": None, "versions": []}, "uncertain_label_ratio": None, "evaluation_artifacts": {}}


def analytics_heatmap(query):
    start, end = date_args(query)
    rows = rows_json(db_query("SELECT bucket_time, calls_total, calls_failed FROM public.call_timeseries WHERE bucket_time >= %s AND bucket_time < %s ORDER BY bucket_time", (start, end)))
    cells = []
    for row in rows:
        dt = datetime.fromisoformat(str(row["bucket_time"]))
        cells.append([dt.hour, (dt.weekday()), round((row.get("calls_failed") or 0) / (row.get("calls_total") or 1) * 100, 2)])
    return {"heatmap": {"days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], "hours": [f"{h:02d}" for h in range(24)], "volume_cells": cells, "error_rate_cells": cells}, "comparison": {"current_period": {}, "previous_period": {}, "deltas": {"calls_total_pct": None, "failure_rate_diff_pp": 0, "asr_diff_pp": 0, "avg_duration_diff_s": 0}}}


def duration_analytics(query):
    start, end = date_args(query)
    row = db_query("SELECT count(*)::int AS records, avg(duration) AS mean, min(duration) AS min, max(duration) AS max FROM public.calls_stream WHERE start_time >= %s AND start_time < %s", (start, end))[0]
    value = rows_json([row])[0]
    return {"records": value["records"], "global": {"duration": {"valid": value["records"], "missing": 0, "invalid": 0, "min": value["min"], "max": value["max"], "mean": value["mean"], "median": None}, "distribution": {}}, "hourly": {}, "golden_hour": {"top_hours": [], "method": "UNAVAILABLE_READ_ONLY_ADAPTER", "hours": []}}


def trace_bucket(query):
    bucket = query.get("bucket_time", [None])[0]
    if not bucket:
        raise ValueError("bucket_time is required")
    rows = db_query("""
        SELECT c.call_id, c.start_time, c.end_time, c.duration,
               c.result_code, c.carrier, c.employee_id,
               e.event_id, e.source_stream_id, e.processing_status,
               e.late_status, e.revision
        FROM public.calls_stream c
        LEFT JOIN public.event_processing_state e ON e.call_id=c.call_id
        WHERE date_trunc('hour', c.start_time)
              + floor(extract(minute FROM c.start_time)/15)*interval '15 min' = %s::timestamp
          AND c.result_code = ANY(%s)
        ORDER BY c.start_time, c.call_id
        LIMIT 500
    """, (bucket, list(TECHNICAL_FAILURE_RESULTS)))
    return rows_json(rows)


def shadow_observations(query):
    limit = min(int(query.get("limit", [500])[0]), 2000)
    return rows_json(db_query(
        """
        SELECT bucket_time, window_minutes, scope, entity_id, error_code,
               detector_name, detector_version, status, score, threshold,
               candidate_state, persistence_streak, recovery_streak, revision,
               provenance, observed_at
        FROM public.shadow_detection_state
        ORDER BY observed_at DESC
        LIMIT %s
        """,
        (limit,),
    ))


def detection_runtime_metadata():
    rows = db_query("""
        WITH sql AS (
            SELECT max(bucket_time) AS latest_bucket,
                   max(bucket_time) FILTER (WHERE is_imputed=false) AS latest_eligible_bucket,
                   max(created_at) AS aggregate_updated_at
            FROM public.call_timeseries
        ), shadow AS (
            SELECT max(bucket_time) AS latest_shadow_bucket,
                   max(observed_at) AS shadow_observed_at
            FROM public.shadow_detection_state
        ), detectors AS (
            SELECT detector_name, max(bucket_time) AS latest_bucket,
                   max(observed_at) AS latest_observed_at,
                   count(*)::integer AS rows
            FROM public.shadow_detection_state
            GROUP BY detector_name
        )
        SELECT sql.latest_bucket, sql.latest_eligible_bucket,
               sql.aggregate_updated_at, shadow.latest_shadow_bucket,
               shadow.shadow_observed_at,
               EXTRACT(EPOCH FROM (sql.latest_eligible_bucket - shadow.latest_shadow_bucket))::integer AS freshness_lag_seconds
        FROM sql CROSS JOIN shadow
    """)
    metadata = rows_json(rows)[0] if rows else {}
    detector_rows = db_query("""
        SELECT detector_name, max(bucket_time) AS latest_bucket,
               max(observed_at) AS latest_observed_at, count(*)::integer AS rows
        FROM public.shadow_detection_state
        GROUP BY detector_name ORDER BY detector_name
    """)
    metadata["detectors"] = rows_json(detector_rows)
    metadata["source"] = "postgres_shadow_detection_state"
    metadata["official_baseline"] = "postgresql.call_timeseries"
    metadata["grain"] = "bucket_time/window_minutes/scope/entity_id/error_code/detector/revision"
    metadata["provisional_rule"] = "latest eligible SQL bucket is_imputed=false; current open bucket is not used as final detection evidence"
    metadata["fallback_reason"] = None
    return metadata


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        allowed = {item.strip() for item in os.getenv("API_ALLOW_ORIGINS", os.getenv("API_ALLOW_ORIGIN", "http://localhost:5173")).split(",") if item.strip()}
        request_origin = self.headers.get("Origin")
        self.send_header("Access-Control-Allow-Origin", request_origin if request_origin in allowed else next(iter(allowed), "http://localhost:5173"))
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send(204, {})

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        try:
            if parsed.path == "/api/v1/health":
                payload = envelope(health(), source="runtime_health")
            elif parsed.path == "/api/v1/operations/summary":
                payload = envelope(summary(query))
            elif parsed.path == "/api/v1/operations/timeseries":
                payload = envelope(timeseries(query))
            elif parsed.path == "/api/v1/carriers/observations":
                payload = envelope(carriers(query), source="sql_aggregate")
            elif parsed.path == "/api/v1/errors/breakdown":
                payload = envelope(errors(query), source="error_detail")
            elif parsed.path == "/api/v1/reports/campaigns":
                payload = envelope(campaigns(query), source="sql_campaign_aggregate")
            elif parsed.path == "/api/v1/errors/trace":
                payload = envelope(trace_bucket(query), source="postgresql.calls_stream", metadata={
                    "grain": "call_id/source_stream_id/result_code/carrier",
                    "trace_contract": "raw CDR joined to event_processing_state",
                })
            elif parsed.path == "/api/v1/anomalies":
                payload = envelope(anomalies(query), source="postgres_shadow_detection_state")
            elif parsed.path == "/api/v1/logs":
                payload = envelope(logs(query), source="public.calls_stream")
            elif parsed.path.startswith("/api/v1/logs/"):
                payload = envelope(log_detail(parsed.path.rsplit("/", 1)[1]), source="calls_stream_trace")
            elif parsed.path == "/api/v1/data-quality":
                payload = envelope(data_quality(), source="postgresql.reconciliation")
            elif parsed.path == "/api/v1/system/health":
                payload = envelope(system_health(), source="runtime_health")
            elif parsed.path == "/api/v1/ml/detectors":
                payload = envelope(ml_detectors(), source="postgres_shadow_detection_state")
            elif parsed.path == "/api/v1/analytics/heatmap":
                payload = envelope(analytics_heatmap(query), source="postgresql.call_timeseries")
            elif parsed.path == "/api/v1/analytics/duration-golden-hour":
                payload = envelope(duration_analytics(query), source="postgresql.calls_stream")
            elif parsed.path == "/api/v1/shadow/observations":
                payload = envelope(
                    shadow_observations(query),
                    source="postgres_shadow_detection_state",
                    metadata=detection_runtime_metadata(),
                )
            else:
                self._send(404, envelope(None, errors=[{"code": "NOT_FOUND"}]))
                return
            self._send(200, payload)
        except Exception as exc:
            self._send(503, envelope(None, errors=[{"code": "DATA_SOURCE_UNAVAILABLE", "message": str(exc)}]))

    def log_message(self, fmt, *args):
        print(f"[read-only-api] {self.address_string()} - {fmt % args}")


if __name__ == "__main__":
    print(f"SCC read-only API listening on http://{HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
