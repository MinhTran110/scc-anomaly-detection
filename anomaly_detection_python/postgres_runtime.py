"""Direct PostgreSQL runtime adapter for FastAPI v2 (Production-Ready).

Implements the exact same API contract as PipelineRuntime while querying and
persisting directly against canonical PostgreSQL tables:
  - public.calls_stream
  - public.call_timeseries
  - public.call_timeseries_error_detail
  - public.detection_incidents
  - public.detection_reviews
  - public.baseline_versions (additive governance table, created on demand)

Does NOT modify canonical SQL aggregation semantics, does NOT enable automatic
Telegram alerting, and keeps HST & ADWIN strictly in SHADOW_ONLY mode.
"""
from __future__ import annotations

import json
import os
import platform
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping, Sequence

import psycopg2
from psycopg2.extras import RealDictCursor, execute_values

try:
    import psutil
except ImportError:
    psutil = None

try:
    import redis as redis_lib
except ImportError:
    redis_lib = None

try:
    from anomaly_detection_python.adwin_drift import TimeConditionedADWIN
    from anomaly_detection_python.cdr_contract import validate_cdr
    from anomaly_detection_python.daily_reporter import compute_dynamic_error_threshold
    from anomaly_detection_python.duration_analytics import duration_summary, golden_hours, hourly_metrics
    from anomaly_detection_python.learning_controller import assess_slot_adaptation
    from anomaly_detection_python.ml_inference_engine import SCCAnomalyInferenceEngine
    from anomaly_detection_python.model_adaptation import (
        build_time_slot_candidate,
        evaluate_time_slot_candidate,
    )
    from anomaly_detection_python.pipeline_runtime import (
        DEFAULT_HOUR_PROFILES,
        PipelineRuntime,
        _floor_15m,
        _fmt_utc,
        _parse_iso,
    )
    from anomaly_detection_python.result_mapping import (
        BUSINESS_FAILURE_RESULTS,
        CONNECTED_RESULTS,
        TECHNICAL_FAILURE_RESULTS,
    )
    from anomaly_detection_python.root_cause import build_root_cause_analysis
except ImportError:
    from adwin_drift import TimeConditionedADWIN
    from cdr_contract import validate_cdr
    from daily_reporter import compute_dynamic_error_threshold
    from duration_analytics import duration_summary, golden_hours, hourly_metrics
    from learning_controller import assess_slot_adaptation
    from ml_inference_engine import SCCAnomalyInferenceEngine
    from model_adaptation import build_time_slot_candidate, evaluate_time_slot_candidate
    from pipeline_runtime import (
        DEFAULT_HOUR_PROFILES,
        PipelineRuntime,
        _floor_15m,
        _fmt_utc,
        _parse_iso,
    )
    from result_mapping import (
        BUSINESS_FAILURE_RESULTS,
        CONNECTED_RESULTS,
        TECHNICAL_FAILURE_RESULTS,
    )
    from root_cause import build_root_cause_analysis


def _json_val(v: Any) -> Any:
    if isinstance(v, datetime):
        return _fmt_utc(v)
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return v


def _clean_row(row: Mapping[str, Any]) -> dict[str, Any]:
    return {k: _json_val(v) for k, v in dict(row).items()}


def collect_host_telemetry() -> dict[str, Any]:
    """Collect real process & host CPU/Memory via psutil (returns NO_TELEMETRY if unavailable)."""
    if psutil is None:
        return {"cpu": "NO_TELEMETRY", "memory": "NO_TELEMETRY"}
    try:
        proc = psutil.Process(os.getpid())
        mem_mb = proc.memory_info().rss / (1024 * 1024)
        vm = psutil.virtual_memory()
        cpu_pct = psutil.cpu_percent(interval=0.05)
        return {
            "cpu": f"{cpu_pct:.1f}% host",
            "memory": f"{mem_mb:.0f} MB proc ({vm.percent:.0f}% host)",
        }
    except Exception:
        return {"cpu": "NO_TELEMETRY", "memory": "NO_TELEMETRY"}


def probe_redis_telemetry() -> dict[str, Any]:
    """Probe Redis connection, stream length, and consumer group lag."""
    host = os.getenv("REDIS_HOST", "127.0.0.1")
    port = int(os.getenv("REDIS_PORT", "6379"))
    stream_name = os.getenv("REDIS_STREAM_NAME", "scc_call_stream")
    if redis_lib is None:
        return {"up": False, "endpoint": f"{host}:{port}", "latency_ms": None, "detail": "redis package not installed"}
    t0 = time.perf_counter()
    try:
        client = redis_lib.Redis(host=host, port=port, db=0, decode_responses=True, socket_connect_timeout=0.4, socket_timeout=0.4)
        client.ping()
        ms = round((time.perf_counter() - t0) * 1000.0, 2)
        xlen = 0
        dlq_len = 0
        groups_info = []
        try:
            xlen = int(client.xlen(stream_name))
            dlq_len = int(client.xlen(f"{stream_name}:dlq"))
            for grp in client.xinfo_groups(stream_name):
                groups_info.append(f"{grp.get('name')}(pending={grp.get('pending', 0)},lag={grp.get('lag', 0)})")
        except Exception:
            pass
        client.close()
        detail = f"Stream {stream_name}: {xlen} entries"
        if groups_info:
            detail += f" · {', '.join(groups_info)}"
        if dlq_len > 0:
            detail += f" · DLQ={dlq_len}"
        return {
            "up": True,
            "endpoint": f"{host}:{port}",
            "latency_ms": ms,
            "xlen": xlen,
            "dlq_len": dlq_len,
            "groups": groups_info,
            "detail": detail,
        }
    except Exception as exc:
        return {
            "up": False,
            "endpoint": f"{host}:{port}",
            "latency_ms": None,
            "detail": f"Redis unreachable ({type(exc).__name__})",
        }


class PostgresRuntimeAdapter:
    """Direct PostgreSQL runtime backing FastAPI v2 with identical API contract."""

    def __init__(self, db_config: dict[str, Any] | None = None):
        self.db_config = db_config or {
            "host": os.getenv("DB1_HOST") or os.getenv("DB_HOST", "127.0.0.1"),
            "port": int(os.getenv("DB1_PORT") or os.getenv("DB_PORT", "5432")),
            "dbname": os.getenv("DB1_NAME") or os.getenv("DB_NAME", "scc_calls"),
            "user": os.getenv("DB1_USER") or os.getenv("DB_USER", "postgres"),
            "password": os.getenv("DB1_PASSWORD") or os.getenv("DB_PASSWORD", "postgrespassword"),
            "connect_timeout": 3,
        }
        self._started_at = datetime.now(timezone.utc)
        self._duplicate_guard_count = 0
        self._conflict_guard_count = 0
        self._ml_engine = SCCAnomalyInferenceEngine()
        # Reuse pure CDR generator helper without opening SQLite
        self._has_campaign_col: bool | None = None
        self._ensure_governance_table()

    def _connect(self):
        return psycopg2.connect(**self.db_config)

    def _ensure_governance_table(self) -> None:
        """Ensure additive baseline_versions & incidents columns exist without altering canonical tables."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS public.baseline_versions (
                        version            VARCHAR(100) PRIMARY KEY,
                        parent_version     VARCHAR(100),
                        status             VARCHAR(20) NOT NULL
                            CHECK (status IN ('ACTIVE', 'SHADOW', 'ARCHIVED', 'ROLLED_BACK')),
                        hour_profiles_json JSONB NOT NULL,
                        adapted_hours_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                        evaluation_json    JSONB,
                        created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
                        updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
                    );
                    """
                )
                cur.execute(
                    """
                    INSERT INTO public.baseline_versions
                        (version, parent_version, status, hour_profiles_json, adapted_hours_json)
                    VALUES ('baseline_v1', NULL, 'ACTIVE', %s::jsonb, '[]'::jsonb)
                    ON CONFLICT (version) DO NOTHING;
                    """,
                    (json.dumps(DEFAULT_HOUR_PROFILES),),
                )
                # Ensure additive runtime incident/review tables exist if 007 wasn't run yet
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS public.runtime_anomalies (
                        incident_id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                        incident_key   VARCHAR(200) NOT NULL UNIQUE,
                        bucket_time    TIMESTAMP WITHOUT TIME ZONE NOT NULL,
                        severity       VARCHAR(20) NOT NULL CHECK (severity IN ('P1', 'P2', 'ML_RISK')),
                        detector_name  VARCHAR(100) NOT NULL,
                        entity_type    VARCHAR(30) NOT NULL,
                        entity_id      VARCHAR(100) NOT NULL,
                        error_code     VARCHAR(50),
                        calls_total    INTEGER NOT NULL,
                        calls_failed   INTEGER NOT NULL,
                        error_rate     DOUBLE PRECISION NOT NULL,
                        avg_duration   DOUBLE PRECISION NOT NULL,
                        anomaly_score  DOUBLE PRECISION,
                        top_reason     TEXT NOT NULL,
                        review_label   VARCHAR(30) NOT NULL DEFAULT 'UNREVIEWED'
                            CHECK (review_label IN ('UNREVIEWED', 'CONFIRMED', 'FALSE_POSITIVE', 'INCONCLUSIVE')),
                        created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
                        updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
                    );
                    CREATE INDEX IF NOT EXISTS idx_runtime_anomalies_bucket ON public.runtime_anomalies (bucket_time DESC);

                    CREATE TABLE IF NOT EXISTS public.runtime_anomaly_reviews (
                        review_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                        incident_id   BIGINT NOT NULL REFERENCES public.runtime_anomalies(incident_id) ON DELETE CASCADE,
                        review_label  VARCHAR(30) NOT NULL CHECK (review_label IN ('CONFIRMED', 'FALSE_POSITIVE', 'INCONCLUSIVE')),
                        reviewer      VARCHAR(100) NOT NULL,
                        rationale     TEXT,
                        submitted_at  TIMESTAMPTZ NOT NULL DEFAULT now()
                    );

                    CREATE TABLE IF NOT EXISTS public.incident_episode_state (
                        episode_key      VARCHAR(200) PRIMARY KEY,
                        lifecycle_status VARCHAR(20) NOT NULL DEFAULT 'OPEN'
                            CHECK (lifecycle_status IN ('OPEN', 'ACKNOWLEDGED', 'RESOLVED')),
                        assigned_to      VARCHAR(100),
                        acknowledged_at  TIMESTAMPTZ,
                        resolved_at      TIMESTAMPTZ,
                        updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
                    );
                    """
                )
            conn.commit()

    def _check_campaign_col(self, cur) -> bool:
        if self._has_campaign_col is None:
            cur.execute(
                """
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema='public' AND table_name='calls_stream' AND column_name='campaign_id'
                )
                """
            )
            self._has_campaign_col = bool(cur.fetchone()[0])
        return self._has_campaign_col

    def _naive(self, iso_or_dt: str | datetime) -> datetime:
        return _parse_iso(iso_or_dt).replace(tzinfo=None)

    def _range_bounds(self, range_key: str = "24h", *, start: str | None = None, end: str | None = None) -> tuple[datetime, datetime]:
        if start and end:
            return self._naive(start), self._naive(end)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT MAX(start_time) FROM public.calls_stream")
                row = cur.fetchone()
        latest = row[0] if row and row[0] else datetime.now(timezone.utc).replace(tzinfo=None)
        end_dt = self._naive(end) if end else (latest + timedelta(seconds=1))
        if start:
            start_dt = self._naive(start)
        elif range_key == "15m":
            start_dt = end_dt - timedelta(minutes=15)
        elif range_key == "1h":
            start_dt = end_dt - timedelta(hours=1)
        elif range_key == "6h":
            start_dt = end_dt - timedelta(hours=6)
        elif range_key == "24h":
            start_dt = end_dt - timedelta(hours=24)
        elif range_key == "7d":
            start_dt = end_dt - timedelta(days=7)
        elif range_key == "30d":
            start_dt = end_dt - timedelta(days=30)
        else:
            start_dt = datetime(2020, 1, 1)
        return start_dt, end_dt

    def _active_hour_profiles(self, cur) -> tuple[str, dict[str, dict[str, float]]]:
        cur.execute(
            "SELECT version, hour_profiles_json FROM public.baseline_versions WHERE status='ACTIVE' ORDER BY updated_at DESC LIMIT 1"
        )
        row = cur.fetchone()
        if not row:
            return "baseline_v1", dict(DEFAULT_HOUR_PROFILES)
        profs = row[1] if isinstance(row[1], dict) else json.loads(row[1])
        return str(row[0]), profs

    # ------------------------------------------------------------------
    # Health, Reconciliation & System Telemetry
    # ------------------------------------------------------------------
    def health(self) -> dict[str, Any]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM public.calls_stream")
                calls_cnt = int(cur.fetchone()[0])
                cur.execute("SELECT COUNT(*) FROM public.call_timeseries")
                ts_cnt = int(cur.fetchone()[0])
                cur.execute("SELECT COUNT(*) FROM public.runtime_anomalies")
                inc_cnt = int(cur.fetchone()[0])
                cur.execute("SELECT COUNT(*) FROM public.runtime_anomalies WHERE review_label = 'UNREVIEWED'")
                unreviewed_cnt = int(cur.fetchone()[0])
                active_ver, _ = self._active_hour_profiles(cur)
        episodes = self.list_incidents(limit=500)
        open_episodes = sum(1 for ep in episodes if ep.get("lifecycle_status") != "RESOLVED")
        reconcile = self.reconcile_raw_vs_aggregate()
        return {
            "service": "scc-outbound-fastapi-v2",
            "status": "healthy",
            "os": f"{platform.system()} {platform.release()}",
            "storage_backend": f"postgresql://{self.db_config['host']}:{self.db_config['port']}/{self.db_config['dbname']}",
            "ml_inference_ready": self._ml_engine.is_ready,
            "active_baseline_version": active_ver,
            "counts": {
                "calls_stream": calls_cnt,
                "call_timeseries": ts_cnt,
                "detection_incidents": inc_cnt,
                "unreviewed_incidents": unreviewed_cnt,
                "unreviewed_anomalies": unreviewed_cnt,
                "open_incidents": open_episodes,
                "total_episodes": len(episodes),
            },
            "reconciliation": reconcile,
        }

    def reconcile_raw_vs_aggregate(self) -> dict[str, Any]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    WITH raw AS (
                        SELECT date_trunc('hour', start_time) + floor(extract(minute FROM start_time)/15)*interval '15 min' AS bucket_time,
                               COUNT(*)::int AS calls_total,
                               COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS calls_failed
                        FROM public.calls_stream
                        WHERE start_time IS NOT NULL
                        GROUP BY 1
                    ), agg AS (
                        SELECT bucket_time, calls_total, calls_failed
                        FROM public.call_timeseries
                        WHERE is_imputed = false
                    )
                    SELECT COALESCE(r.bucket_time, a.bucket_time) AS bucket_time,
                           r.calls_total, a.calls_total, r.calls_failed, a.calls_failed
                    FROM raw r FULL OUTER JOIN agg a USING (bucket_time)
                    WHERE r.calls_total IS DISTINCT FROM a.calls_total
                       OR r.calls_failed IS DISTINCT FROM a.calls_failed
                    ORDER BY 1
                    """,
                    (list(TECHNICAL_FAILURE_RESULTS),),
                )
                all_mismatches = [
                    {"bucket_time": _fmt_utc(r[0]), "raw": [r[1], r[3]], "agg": [r[2], r[4]]}
                    for r in cur.fetchall()
                ]
                cur.execute(
                    """
                    SELECT
                        COUNT(DISTINCT date_trunc('hour', start_time) + floor(extract(minute FROM start_time)/15)*interval '15 min'),
                        MAX(date_trunc('hour', start_time) + floor(extract(minute FROM start_time)/15)*interval '15 min')
                    FROM public.calls_stream WHERE start_time IS NOT NULL
                    """
                )
                row_raw = cur.fetchone()
                raw_b = int(row_raw[0] or 0)
                latest_raw_bucket = _fmt_utc(row_raw[1]) if row_raw[1] is not None else None
                cur.execute("SELECT COUNT(*) FROM public.call_timeseries WHERE is_imputed = false")
                agg_b = int(cur.fetchone()[0])
                queued_buckets: set[str] = set()
                try:
                    cur.execute(
                        "SELECT bucket_time FROM public.aggregate_rebuild_queue WHERE status IN ('PENDING', 'PROCESSING')"
                    )
                    queued_buckets = {_fmt_utc(r[0]) for r in cur.fetchall() if r[0] is not None}
                except Exception:
                    queued_buckets = set()

        in_flight = [
            m for m in all_mismatches
            if m["bucket_time"] == latest_raw_bucket or m["bucket_time"] in queued_buckets
        ]
        closed_mismatches = [
            m for m in all_mismatches
            if m["bucket_time"] != latest_raw_bucket and m["bucket_time"] not in queued_buckets
        ]
        if closed_mismatches:
            status = "MISMATCH"
        elif in_flight:
            status = "SYNCING"
        else:
            status = "MATCH"

        return {
            "status": status,
            "raw_buckets": raw_b,
            "agg_buckets": agg_b,
            "mismatch_count": len(all_mismatches),
            "closed_mismatch_count": len(closed_mismatches),
            "syncing_count": len(in_flight),
            "sample_mismatches": all_mismatches[:10],
        }

    def summary(
        self,
        range_key: str = "24h",
        *,
        start: str | None = None,
        end: str | None = None,
        carrier: str | None = None,
        error_code: str | None = None,
        campaign_id: int | None = None,
    ) -> dict[str, Any]:
        start_dt, end_dt = self._range_bounds(range_key, start=start, end=end)
        clauses = ["start_time >= %s", "start_time < %s"]
        args: list[Any] = [start_dt, end_dt]
        if carrier and carrier != "All":
            clauses.append("carrier = %s")
            args.append(carrier)
        if error_code and error_code != "All":
            clauses.append("result_code = %s")
            args.append(error_code)
        if campaign_id is not None:
            clauses.append("campaign_id = %s")
            args.append(int(campaign_id))

        inc_clauses = ["bucket_time >= %s", "bucket_time < %s", "review_label != 'FALSE_POSITIVE'"]
        inc_args: list[Any] = [start_dt, end_dt]
        if carrier and carrier != "All":
            inc_clauses.append("(entity_id = %s OR entity_type = 'SYSTEM')")
            inc_args.append(carrier)
        if error_code and error_code != "All":
            inc_clauses.append("error_code = %s")
            inc_args.append(error_code)

        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    f"""
                    SELECT COUNT(*)::int AS calls_total,
                           COUNT(*) FILTER (WHERE result_code = 'ANSWERED')::int AS calls_answered,
                           COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS calls_connected,
                           COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS technical_failures,
                           COALESCE(ROUND(AVG(duration)::numeric, 2), 0.0) AS avg_duration,
                           MAX(start_time) AS latest_event_time
                    FROM public.calls_stream
                    WHERE {' AND '.join(clauses)}
                    """,
                    [list(CONNECTED_RESULTS), list(TECHNICAL_FAILURE_RESULTS), *args],
                )
                row = cur.fetchone()
                cur.execute(
                    "SELECT MAX(bucket_time) AS latest_aggregate_time, COUNT(*)::int AS buckets FROM public.call_timeseries WHERE bucket_time >= %s AND bucket_time < %s",
                    (start_dt, end_dt),
                )
                agg_row = cur.fetchone()
                cur.execute(
                    f"SELECT severity, COUNT(*)::int AS cnt FROM public.runtime_anomalies WHERE {' AND '.join(inc_clauses)} GROUP BY severity",
                    inc_args,
                )
                inc_counts = {str(r["severity"]): int(r["cnt"]) for r in cur.fetchall()}
            with conn.cursor() as cur2:
                active_ver, _ = self._active_hour_profiles(cur2)

        total = int(row["calls_total"] or 0)
        connected = int(row["calls_connected"] or 0)
        answered = int(row["calls_answered"] or 0)
        tech_fail = int(row["technical_failures"] or 0)
        latest_evt = _fmt_utc(row["latest_event_time"]) if row["latest_event_time"] else None
        latest_agg = _fmt_utc(agg_row["latest_aggregate_time"]) if agg_row["latest_aggregate_time"] else None
        freshness_s = (
            round(max(0.0, (datetime.now(timezone.utc) - _parse_iso(latest_evt)).total_seconds()), 1)
            if latest_evt
            else None
        )
        return {
            "range": {"key": range_key, "start": _fmt_utc(start_dt), "end": _fmt_utc(end_dt)},
            "calls_total": total,
            "calls_answered": answered,
            "calls_connected": connected,
            "technical_failures": tech_fail,
            "asr_pct": round(100.0 * answered / total, 2) if total else 0.0,
            "connection_rate_pct": round(100.0 * connected / total, 2) if total else 0.0,
            "failure_rate_pct": round(100.0 * tech_fail / total, 2) if total else 0.0,
            "avg_duration": float(row["avg_duration"] or 0.0),
            "latest_event_time": latest_evt,
            "latest_aggregate_time": latest_agg,
            "freshness_lag_seconds": freshness_s,
            "buckets": int(agg_row["buckets"] or 0),
            "incidents": {
                "P1": inc_counts.get("P1", 0),
                "P2": inc_counts.get("P2", 0),
                "ML_RISK": inc_counts.get("ML_RISK", 0),
            },
            "active_baseline_version": active_ver,
        }

    def timeseries(
        self,
        range_key: str = "24h",
        *,
        start: str | None = None,
        end: str | None = None,
        carrier: str | None = None,
        error_code: str | None = None,
        campaign_id: int | None = None,
    ) -> list[dict[str, Any]]:
        start_dt, end_dt = self._range_bounds(range_key, start=start, end=end)
        with self._connect() as conn:
            with conn.cursor() as cur_p:
                _, profiles = self._active_hour_profiles(cur_p)
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT bucket_time, severity, review_label FROM public.runtime_anomalies WHERE bucket_time >= %s AND bucket_time < %s",
                    (start_dt, end_dt),
                )
                inc_by_bucket: dict[str, list[str]] = defaultdict(list)
                for r in cur.fetchall():
                    if r["review_label"] != "FALSE_POSITIVE":
                        inc_by_bucket[_fmt_utc(r["bucket_time"])].append(str(r["severity"]))

                if (carrier and carrier != "All") or (error_code and error_code != "All") or campaign_id is not None:
                    clauses = ["start_time >= %s", "start_time < %s"]
                    args: list[Any] = [start_dt, end_dt]
                    if carrier and carrier != "All":
                        clauses.append("carrier = %s")
                        args.append(carrier)
                    if error_code and error_code != "All":
                        clauses.append("result_code = %s")
                        args.append(error_code)
                    if campaign_id is not None:
                        clauses.append("campaign_id = %s")
                        args.append(int(campaign_id))
                    cur.execute(
                        f"""
                        SELECT date_trunc('hour', start_time) + floor(extract(minute FROM start_time)/15)*interval '15 min' AS bucket_time,
                               COUNT(*)::int AS calls_total,
                               COUNT(*) FILTER (WHERE result_code = 'ANSWERED')::int AS calls_answered,
                               COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS calls_connected,
                               COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS calls_failed,
                               COALESCE(ROUND(AVG(duration)::numeric, 2), 0.0) AS avg_duration,
                               false AS is_imputed,
                               '-' AS failed_carrier, '-' AS specific_error
                        FROM public.calls_stream
                        WHERE {' AND '.join(clauses)}
                        GROUP BY 1 ORDER BY 1 ASC
                        """,
                        [list(CONNECTED_RESULTS), list(TECHNICAL_FAILURE_RESULTS), *args],
                    )
                else:
                    cur.execute(
                        """
                        SELECT bucket_time, calls_total, calls_connected, calls_failed,
                               failed_carrier, specific_error, avg_duration, is_imputed
                        FROM public.call_timeseries
                        WHERE bucket_time >= %s AND bucket_time < %s
                        ORDER BY bucket_time ASC
                        """,
                        (start_dt, end_dt),
                    )
                rows = cur.fetchall()

        out = []
        for r in rows:
            bt_dt = r["bucket_time"]
            bt = _fmt_utc(bt_dt)
            hour = bt_dt.hour
            prof = profiles.get(str(hour), {"mean": 180.0, "stddev": 25.0})
            total = int(r["calls_total"])
            failed = int(r["calls_failed"])
            out.append({
                "bucket_time": bt,
                "hour": hour,
                "calls_total": total,
                "calls_answered": int(r.get("calls_answered", r["calls_connected"])),
                "calls_connected": int(r["calls_connected"]),
                "calls_failed": failed,
                "failure_rate_pct": round(100.0 * failed / total, 2) if total else 0.0,
                "avg_duration": float(r["avg_duration"] or 0.0),
                "failed_carrier": r["failed_carrier"] or "-",
                "specific_error": r["specific_error"] or "-",
                "is_imputed": bool(r["is_imputed"]),
                "baseline_mean": float(prof["mean"]),
                "baseline_upper": round(float(prof["mean"]) + 2.5 * max(float(prof["stddev"]), 10.0), 1),
                "severities": sorted(set(inc_by_bucket.get(bt, []))),
            })
        return out

    def carriers(
        self,
        range_key: str = "24h",
        carrier: str | None = None,
        *,
        start: str | None = None,
        end: str | None = None,
        error_code: str | None = None,
    ) -> list[dict[str, Any]]:
        start_dt, end_dt = self._range_bounds(range_key, start=start, end=end)
        clauses = ["start_time >= %s", "start_time < %s"]
        args: list[Any] = [start_dt, end_dt]
        if carrier and carrier != "All":
            clauses.append("carrier = %s")
            args.append(carrier)
        if error_code and error_code != "All":
            clauses.append("result_code = %s")
            args.append(error_code)
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    f"""
                    SELECT COALESCE(NULLIF(trim(carrier), ''), 'UNKNOWN') AS carrier,
                           COUNT(*)::int AS calls_total,
                           COUNT(*) FILTER (WHERE result_code = 'ANSWERED')::int AS calls_answered,
                           COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS calls_connected,
                           COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS technical_failures,
                           COALESCE(ROUND(AVG(duration)::numeric, 2), 0.0) AS avg_duration
                    FROM public.calls_stream
                    WHERE {' AND '.join(clauses)}
                    GROUP BY 1 ORDER BY calls_total DESC
                    """,
                    [list(CONNECTED_RESULTS), list(TECHNICAL_FAILURE_RESULTS), *args],
                )
                rows = cur.fetchall()
        out = []
        for r in rows:
            total = int(r["calls_total"])
            ans = int(r["calls_answered"])
            conn_c = int(r["calls_connected"])
            fail = int(r["technical_failures"])
            out.append({
                "carrier": r["carrier"],
                "calls_total": total,
                "calls_answered": ans,
                "calls_connected": conn_c,
                "technical_failures": fail,
                "asr_pct": round(100.0 * ans / total, 2) if total else 0.0,
                "connection_rate_pct": round(100.0 * conn_c / total, 2) if total else 0.0,
                "failure_rate": round(100.0 * fail / total, 2) if total else 0.0,
                "avg_duration": float(r["avg_duration"] or 0.0),
            })
        return out

    def errors(
        self,
        range_key: str = "24h",
        carrier: str | None = None,
        error_code: str | None = None,
        *,
        start: str | None = None,
        end: str | None = None,
        campaign_id: int | None = None,
    ) -> list[dict[str, Any]]:
        start_dt, end_dt = self._range_bounds(range_key, start=start, end=end)
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                if campaign_id is not None:
                    clauses = ["start_time >= %s", "start_time < %s", "campaign_id = %s", "result_code = ANY(%s)"]
                    args: list[Any] = [start_dt, end_dt, int(campaign_id), list(TECHNICAL_FAILURE_RESULTS)]
                    if carrier and carrier != "All":
                        clauses.append("carrier = %s")
                        args.append(carrier)
                    if error_code and error_code != "All":
                        clauses.append("result_code = %s")
                        args.append(error_code)
                    cur.execute(
                        f"""
                        SELECT result_code AS error_code,
                               COALESCE(NULLIF(trim(carrier), ''), 'UNKNOWN') AS carrier,
                               COUNT(*)::int AS calls_failed,
                               COUNT(DISTINCT date_trunc('hour', start_time) + floor(extract(minute FROM start_time)/15)*interval '15 min')::int AS affected_buckets
                        FROM public.calls_stream
                        WHERE {' AND '.join(clauses)}
                        GROUP BY 1, 2 ORDER BY calls_failed DESC LIMIT 100
                        """,
                        args,
                    )
                    return [dict(r) for r in cur.fetchall()]
                clauses = ["bucket_time >= %s", "bucket_time < %s"]
                args = [start_dt, end_dt]
                if carrier and carrier != "All":
                    clauses.append("carrier = %s")
                    args.append(carrier)
                if error_code and error_code != "All":
                    clauses.append("error_code = %s")
                    args.append(error_code)
                cur.execute(
                    f"""
                    SELECT error_code, carrier, SUM(calls_failed)::int AS calls_failed, COUNT(DISTINCT bucket_time)::int AS affected_buckets
                    FROM public.call_timeseries_error_detail
                    WHERE {' AND '.join(clauses)}
                    GROUP BY error_code, carrier ORDER BY calls_failed DESC LIMIT 100
                    """,
                    args,
                )
                return [dict(r) for r in cur.fetchall()]

    def carrier_detail(self, carrier: str, *, range_key: str = "7d", start: str | None = None, end: str | None = None) -> dict[str, Any]:
        obs = self.carriers(range_key, carrier=carrier, start=start, end=end)
        ts = self.timeseries(range_key, start=start, end=end, carrier=carrier)
        errs = self.errors(range_key, carrier=carrier, start=start, end=end)
        anoms = self.list_anomalies(range_key=range_key, start=start, end=end, carrier=carrier, limit=30)
        return {"carrier": carrier, "summary": obs[0] if obs else None, "timeseries": ts, "errors": errs, "anomalies": anoms}

    def duration_golden_hour(
        self,
        range_key: str = "7d",
        *,
        start: str | None = None,
        end: str | None = None,
        carrier: str | None = None,
        error_code: str | None = None,
        campaign_id: int | None = None,
    ) -> dict[str, Any]:
        start_dt, end_dt = self._range_bounds(range_key, start=start, end=end)
        clauses = ["start_time >= %s", "start_time < %s"]
        args: list[Any] = [start_dt, end_dt]
        if carrier and carrier != "All":
            clauses.append("carrier = %s")
            args.append(carrier)
        if error_code and error_code != "All":
            clauses.append("result_code = %s")
            args.append(error_code)
        if campaign_id is not None:
            clauses.append("campaign_id = %s")
            args.append(int(campaign_id))
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    f"SELECT call_id, start_time, end_time, duration, result_code, carrier FROM public.calls_stream WHERE {' AND '.join(clauses)}",
                    args,
                )
                records = [dict(r) for r in cur.fetchall()]

        summary = duration_summary(records)
        global_hourly = hourly_metrics(records, dimension="GLOBAL").get("GLOBAL", {})
        top = golden_hours(records, top_n=3)
        buckets = {"0s": 0, "1-10s": 0, "11-30s": 0, "31-60s": 0, "61-180s": 0, "181s+": 0}
        for sec, cnt in summary.get("distribution_seconds", {}).items():
            s = int(sec)
            if s == 0: buckets["0s"] += cnt
            elif s <= 10: buckets["1-10s"] += cnt
            elif s <= 30: buckets["11-30s"] += cnt
            elif s <= 60: buckets["31-60s"] += cnt
            elif s <= 180: buckets["61-180s"] += cnt
            else: buckets["181s+"] += cnt
        quality = summary.get("quality", {})
        return {
            "records": summary["records"],
            "global": {
                "duration": {
                    "valid": quality.get("VALID_DURATION", 0),
                    "missing": quality.get("MISSING_DURATION", 0),
                    "invalid": quality.get("INVALID_DURATION", 0),
                    "min": summary["min_seconds"],
                    "max": summary["max_seconds"],
                    "mean": summary["mean_seconds"],
                    "median": summary["median_seconds"],
                },
                "distribution": buckets,
            },
            "hourly": {
                h: {"calls_total": st["calls_total"], "technical_failures": st["technical_failures"], "technical_failure_rate": st["failure_rate"]}
                for h, st in global_hourly.items()
            },
            "golden_hour": {
                "top_hours": [item["hour"] for item in top],
                "method": "data_driven_top_observed_volume",
                "hours": [{"hour": item["hour"], "calls_total": item["calls_total"], "technical_failure_rate": item["failure_rate"]} for item in top],
            },
        }

    def analytics_heatmap_and_compare(
        self,
        *,
        range_key: str = "7d",
        start: str | None = None,
        end: str | None = None,
        carrier: str | None = None,
        error_code: str | None = None,
        campaign_id: int | None = None,
    ) -> dict[str, Any]:
        start_dt, end_dt = self._range_bounds(range_key, start=start, end=end)
        span = end_dt - start_dt
        prev_start_dt = start_dt - span

        clauses = ["start_time >= %s", "start_time < %s"]
        args: list[Any] = [start_dt, end_dt]
        if carrier and carrier != "All":
            clauses.append("carrier = %s")
            args.append(carrier)
        if error_code and error_code != "All":
            clauses.append("result_code = %s")
            args.append(error_code)
        if campaign_id is not None:
            clauses.append("campaign_id = %s")
            args.append(int(campaign_id))

        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT (EXTRACT(ISODOW FROM start_time)::int - 1) AS dow,
                           EXTRACT(HOUR FROM start_time)::int AS hr,
                           COUNT(*)::int AS tot,
                           COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS err
                    FROM public.calls_stream
                    WHERE {' AND '.join(clauses)}
                    GROUP BY 1, 2
                    """,
                    [list(TECHNICAL_FAILURE_RESULTS), *args],
                )
                grid = {(int(r[0]), int(r[1])): (int(r[2]), int(r[3])) for r in cur.fetchall()}

        days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        hours = list(range(8, 18))
        vol_cells, err_cells = [], []
        for d_idx in range(7):
            for h_idx, h in enumerate(hours):
                tot, err = grid.get((d_idx, h), (0, 0))
                vol_cells.append([h_idx, d_idx, tot])
                err_cells.append([h_idx, d_idx, round(100.0 * err / tot, 2) if tot else 0.0])

        cur_s = self.summary(range_key, start=_fmt_utc(start_dt), end=_fmt_utc(end_dt), carrier=carrier, error_code=error_code, campaign_id=campaign_id)
        prev_s = self.summary(range_key, start=_fmt_utc(prev_start_dt), end=_fmt_utc(start_dt), carrier=carrier, error_code=error_code, campaign_id=campaign_id)

        def pct_delta(c: float, p: float) -> float | None:
            return None if p == 0 else round(((c - p) / p) * 100.0, 2)

        return {
            "heatmap": {"days": days, "hours": [f"{h:02d}:00" for h in hours], "volume_cells": vol_cells, "error_rate_cells": err_cells},
            "comparison": {
                "current_period": {"start": _fmt_utc(start_dt), "end": _fmt_utc(end_dt), **cur_s},
                "previous_period": {"start": _fmt_utc(prev_start_dt), "end": _fmt_utc(start_dt), **prev_s},
                "deltas": {
                    "calls_total_pct": pct_delta(cur_s["calls_total"], prev_s["calls_total"]),
                    "failure_rate_diff_pp": round(cur_s["failure_rate_pct"] - prev_s["failure_rate_pct"], 2),
                    "asr_diff_pp": round(cur_s["asr_pct"] - prev_s["asr_pct"], 2),
                    "avg_duration_diff_s": round(cur_s["avg_duration"] - prev_s["avg_duration"], 2),
                },
            },
        }

    # ------------------------------------------------------------------
    # Logs & Traces Explorer (PostgreSQL)
    # ------------------------------------------------------------------
    def _parse_pg_log_query(self, q: str | None, has_campaign: bool) -> tuple[list[str], list[Any]]:
        if not q or not q.strip():
            return [], []
        clauses, args = [], []
        for raw_token in q.strip().split():
            if raw_token.upper() in {"AND", "OR"}:
                continue
            negate = raw_token.startswith("-")
            token = raw_token[1:] if negate else raw_token
            if ":" in token:
                field, val = token.split(":", 1)
                field = field.lstrip("@").lower()
                val = val.strip('"').strip("'")
                if not val:
                    continue
                op = "!=" if negate else "="
                like_op = "NOT ILIKE" if negate else "ILIKE"
                if field in {"call_id", "id", "event_id"}:
                    digits = "".join(ch for ch in val if ch.isdigit())
                    if digits:
                        clauses.append(f"call_id {op} %s")
                        args.append(int(digits))
                elif field == "carrier":
                    clauses.append(f"UPPER(carrier) {op} UPPER(%s)")
                    args.append(val)
                elif field in {"error", "error_code", "result", "result_code", "status"}:
                    clauses.append(f"result_code {like_op} %s")
                    args.append(f"%{val}%")
                elif field == "campaign_id" and has_campaign and val.isdigit():
                    clauses.append(f"campaign_id {op} %s")
                    args.append(int(val))
                elif field == "employee_id" and val.isdigit():
                    clauses.append(f"employee_id {op} %s")
                    args.append(int(val))
            else:
                val = token.strip('"').strip("'")
                if not val:
                    continue
                if val.isdigit():
                    if negate:
                        clauses.append("call_id != %s")
                        args.append(int(val))
                    else:
                        clauses.append("(call_id = %s OR result_code ILIKE %s)")
                        args.extend([int(val), f"%{val}%"])
                else:
                    if negate:
                        clauses.append("(carrier NOT ILIKE %s AND result_code NOT ILIKE %s)")
                    else:
                        clauses.append("(carrier ILIKE %s OR result_code ILIKE %s)")
                    args.extend([f"%{val}%", f"%{val}%"])
        return clauses, args

    def query_logs(
        self,
        *,
        range_key: str = "24h",
        start: str | None = None,
        end: str | None = None,
        q: str | None = None,
        carrier: str | None = None,
        error_code: str | None = None,
        result_class: str | None = None,
        data_quality: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        start_dt, end_dt = self._range_bounds(range_key, start=start, end=end)
        lim = min(max(int(limit), 1), 200)
        off = max(int(offset), 0)
        with self._connect() as conn:
            with conn.cursor() as cur_c:
                has_camp = self._check_campaign_col(cur_c)
            clauses = ["start_time >= %s", "start_time < %s"]
            args: list[Any] = [start_dt, end_dt]
            if carrier and carrier != "All":
                clauses.append("carrier = %s")
                args.append(carrier)
            if error_code and error_code != "All":
                clauses.append("result_code = %s")
                args.append(error_code)
            if result_class == "TECHNICAL_FAILURE":
                clauses.append("result_code = ANY(%s)")
                args.append(list(TECHNICAL_FAILURE_RESULTS))
            elif result_class == "CONNECTED":
                clauses.append("result_code = ANY(%s)")
                args.append(list(CONNECTED_RESULTS))
            elif result_class == "BUSINESS_FAILURE":
                clauses.append("result_code = ANY(%s)")
                args.append(list(BUSINESS_FAILURE_RESULTS))
            if data_quality == "VALID":
                clauses.append("duration >= 0")
            elif data_quality == "ZERO_DURATION":
                clauses.append("duration = 0")
            elif data_quality == "SHORT_BOT":
                clauses.append("duration <= 4")

            qc, qa = self._parse_pg_log_query(q, has_camp)
            clauses.extend(qc)
            args.extend(qa)
            where = " AND ".join(clauses)
            camp_sel = "campaign_id" if has_camp else "NULL::int AS campaign_id"

            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(f"SELECT COUNT(*)::int AS total FROM public.calls_stream WHERE {where}", args)
                total = int(cur.fetchone()["total"])
                cur.execute(
                    f"""
                    SELECT call_id, start_time, end_time, duration, result_code, carrier, employee_id, {camp_sel}
                    FROM public.calls_stream
                    WHERE {where}
                    ORDER BY start_time DESC, call_id DESC
                    LIMIT %s OFFSET %s
                    """,
                    [*args, lim, off],
                )
                rows = cur.fetchall()
                cur.execute(
                    f"""
                    SELECT date_trunc('hour', start_time) AS bucket,
                           COUNT(*)::int AS total,
                           COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS errors
                    FROM public.calls_stream
                    WHERE {where}
                    GROUP BY 1 ORDER BY 1 ASC LIMIT 168
                    """,
                    [list(TECHNICAL_FAILURE_RESULTS), *args],
                )
                hist_rows = cur.fetchall()

        items = []
        for r in rows:
            code = str(r["result_code"] or "")
            is_tech = code in TECHNICAL_FAILURE_RESULTS
            is_conn = code in CONNECTED_RESULTS
            items.append({
                "event_id": f"cdr-{r['call_id']}",
                "call_id": int(r["call_id"]),
                "timestamp": _fmt_utc(r["start_time"]),
                "end_time": _fmt_utc(r["end_time"]) if r["end_time"] else "",
                "duration": int(r["duration"] or 0),
                "carrier": r["carrier"] or "UNKNOWN",
                "result_code": code,
                "error_code": code if is_tech else None,
                "event_status": "ERROR" if is_tech else "CONNECTED" if is_conn else "BUSINESS_NON_CONNECT",
                "processing_status": "AGGREGATED",
                "data_quality": "VALID" if (r["duration"] is not None and int(r["duration"]) >= 0) else "INVALID",
                "source": "public.calls_stream",
                "provenance": "postgresql_canonical",
                "employee_id": int(r["employee_id"] or 0),
                "campaign_id": r["campaign_id"],
                "customer_id": None,
                "ingested_at": _fmt_utc(r["end_time"] or r["start_time"]),
            })
        return {
            "total": total,
            "limit": lim,
            "offset": off,
            "range": {"start": _fmt_utc(start_dt), "end": _fmt_utc(end_dt)},
            "histogram": [{"bucket": _fmt_utc(r["bucket"]), "total": int(r["total"]), "errors": int(r["errors"])} for r in hist_rows],
            "items": items,
        }

    def log_detail(self, call_id: int) -> dict[str, Any]:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM public.calls_stream WHERE call_id = %s", (call_id,))
                row = cur.fetchone()
                if not row:
                    raise KeyError(f"call_id={call_id} not found")
                raw = _clean_row(row)
                b_dt = _floor_15m(row["start_time"])
                b_iso = _fmt_utc(b_dt)
                cur.execute("SELECT * FROM public.call_timeseries WHERE bucket_time = %s", (b_dt,))
                ts_row = cur.fetchone()
                cur.execute(
                    "SELECT * FROM public.call_timeseries_error_detail WHERE bucket_time = %s AND carrier = %s",
                    (b_dt, row["carrier"]),
                )
                err_rows = [_clean_row(r) for r in cur.fetchall()]
                cur.execute("SELECT * FROM public.runtime_anomalies WHERE bucket_time = %s ORDER BY incident_id DESC", (b_dt,))
                inc_rows = [_clean_row(r) for r in cur.fetchall()]

        return {
            "event_id": f"cdr-{call_id}",
            "raw_cdr": raw,
            "event_processing_state": {
                "event_id": f"cdr-{call_id}",
                "call_id": call_id,
                "bucket_time": b_iso,
                "ack_status": "COMMITTED",
                "duplicate_status": "UNIQUE",
                "conflict_status": "NONE",
                "processing_status": "AGGREGATED",
                "data_quality": "VALID" if int(raw.get("duration") or 0) >= 0 else "INVALID",
            },
            "provenance": {
                "canonical_table": "public.calls_stream",
                "aggregate_table": "public.call_timeseries",
                "storage": f"postgresql://{self.db_config['host']}:{self.db_config['port']}/{self.db_config['dbname']}",
                "event_time_field": "start_time",
                "timezone": "UTC",
            },
            "processing_timeline": [
                {"stage": "CALL_STARTED", "timestamp": raw["start_time"], "detail": f"Carrier {raw['carrier']}"},
                {"stage": "CALL_ENDED", "timestamp": raw["end_time"], "detail": f"Result {raw['result_code']} ({raw['duration']}s)"},
                {"stage": "PERSISTED_POSTGRES", "timestamp": raw["end_time"], "detail": "Committed to public.calls_stream"},
                {
                    "stage": "AGGREGATED_15M",
                    "timestamp": _fmt_utc(ts_row["created_at"]) if ts_row and ts_row.get("created_at") else raw["end_time"],
                    "detail": f"Bucket {b_iso} ({ts_row['calls_total']} calls)" if ts_row else f"Bucket {b_iso}",
                },
            ],
            "bucket_aggregate": _clean_row(ts_row) if ts_row else None,
            "related_errors": err_rows,
            "related_anomalies": inc_rows,
        }

    # ------------------------------------------------------------------
    # Detection, Anomalies, Incidents & Reviews (PostgreSQL)
    # ------------------------------------------------------------------
    def scan_and_detect_recent_buckets(self, *, limit_buckets: int = 200) -> int:
        """Evaluate recent PostgreSQL call_timeseries buckets through Tier-1 P1.4 + Tier-2 ML."""
        created = 0
        with self._connect() as conn:
            with conn.cursor() as cur_p:
                version, profiles = self._active_hour_profiles(cur_p)
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT bucket_time, calls_total, calls_connected, calls_failed,
                           failed_carrier, specific_error, avg_duration, is_imputed
                    FROM public.call_timeseries
                    WHERE is_imputed = false
                    ORDER BY bucket_time DESC
                    LIMIT %s
                    """,
                    (limit_buckets,),
                )
                rows = cur.fetchall()
                bt_list = [r["bucket_time"] for r in rows]
                top_err_by_bt: dict[Any, tuple[str, str]] = {}
                if bt_list:
                    cur.execute(
                        """
                        SELECT DISTINCT ON (bucket_time)
                               bucket_time, carrier, error_code
                        FROM public.call_timeseries_error_detail
                        WHERE bucket_time = ANY(%s)
                        ORDER BY bucket_time, calls_failed DESC, carrier ASC, error_code ASC
                        """,
                        (bt_list,),
                    )
                    for er in cur.fetchall():
                        top_err_by_bt[er["bucket_time"]] = (str(er["carrier"]), str(er["error_code"]))

            with conn.cursor() as cur:
                for row in rows:
                    bt_dt = row["bucket_time"]
                    bt_iso = _fmt_utc(bt_dt)
                    hour, dow = bt_dt.hour, bt_dt.weekday()
                    calls_total = int(row["calls_total"])
                    calls_failed = int(row["calls_failed"])
                    calls_connected = int(row["calls_connected"])
                    avg_duration = float(row["avg_duration"] or 0.0)
                    error_rate = calls_failed / calls_total if calls_total > 0 else 0.0
                    conn_rate = calls_connected / calls_total if calls_total > 0 else 0.0
                    dom_carrier, dom_error = top_err_by_bt.get(
                        bt_dt,
                        (str(row["failed_carrier"] or "-"), str(row["specific_error"] or "-")),
                    )
                    failed_carrier = dom_carrier
                    specific_error = dom_error

                    prof = profiles.get(str(hour), {"mean": 180.0, "stddev": 25.0})
                    mu = float(prof["mean"])
                    sd = max(float(prof["stddev"]), 10.0)
                    z_vol = (calls_total - mu) / sd
                    dyn_thresh = compute_dynamic_error_threshold(calls_total)

                    cands = []
                    if calls_total <= 15 and mu >= 50.0 and dow < 5 and 8 <= hour <= 17:
                        cands.append((f"P1_DROP|{bt_iso}", "P1", f"P1_4_STATISTICAL:{version}", "SYSTEM", "PBX_OUTBOUND", "DROP_TRAFFIC", round(z_vol, 3), f"Sập lưu lượng PBX: {calls_total} cuộc/15p vs kỳ vọng {mu:.0f} ({hour:02d}h)."))
                    if calls_total >= 40 and calls_failed >= 10 and error_rate >= dyn_thresh:
                        cands.append((f"P1_SIP|{bt_iso}|{failed_carrier}|{specific_error}", "P1", f"P1_4_STATISTICAL:{version}", "CARRIER", failed_carrier, specific_error, round(error_rate, 4), f"Lỗi SIP {specific_error} trên {failed_carrier}: {calls_failed}/{calls_total} ({error_rate*100:.1f}% >= Wilson {dyn_thresh*100:.1f}%)."))
                    if z_vol >= 2.5 and calls_total >= mu + 60:
                        cands.append((f"P2_SURGE|{bt_iso}", "P2", f"P1_4_STATISTICAL:{version}", "SYSTEM", f"HOUR_{hour:02d}", "TRAFFIC_SPIKE", round(z_vol, 3), f"Đột biến tải {hour:02d}h: {calls_total} cuộc (kỳ vọng {mu:.0f}±{sd:.0f}, Z={z_vol:.1f})."))

                    ml_res = self._ml_engine.predict_bucket(
                        calls_total=calls_total, calls_failed=calls_failed, avg_duration=avg_duration,
                        hour=hour, dayofweek=dow, failed_carrier=failed_carrier, specific_error=specific_error,
                    )
                    is_stuck_bot = calls_total >= 50 and (avg_duration <= 6.0 or conn_rate <= 0.35) and error_rate < dyn_thresh
                    if is_stuck_bot or (ml_res["is_anomaly"] and not cands and ml_res["anomaly_score"] <= -0.10):
                        reason = (
                            f"Nghi vấn kẹt bot/chất lượng kém: ACD {avg_duration:.1f}s, kết nối {conn_rate*100:.1f}% (IF={ml_res['anomaly_score']})."
                            if is_stuck_bot
                            else f"{ml_res['top_reason']} (IF={ml_res['anomaly_score']})."
                        )
                        cands.append((f"ML_RISK|{bt_iso}", "ML_RISK", "ML_ISOLATION_FOREST_V2", "SYSTEM", f"HOUR_{hour:02d}", "QUALITY_DEGRADATION" if is_stuck_bot else "MULTIVARIATE_ANOMALY", float(ml_res["anomaly_score"]), reason))

                    for key, sev, det, etype, eid, ecode, score, reason in cands:
                        cur.execute(
                            """
                            INSERT INTO public.runtime_anomalies
                                (incident_key, bucket_time, severity, detector_name, entity_type, entity_id,
                                 error_code, calls_total, calls_failed, error_rate, avg_duration, anomaly_score, top_reason)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (incident_key) DO UPDATE SET
                                calls_total = EXCLUDED.calls_total,
                                calls_failed = EXCLUDED.calls_failed,
                                error_rate = EXCLUDED.error_rate,
                                avg_duration = EXCLUDED.avg_duration,
                                anomaly_score = EXCLUDED.anomaly_score,
                                top_reason = EXCLUDED.top_reason,
                                updated_at = now()
                            """,
                            (key, bt_dt, sev, det, etype, eid, ecode, calls_total, calls_failed, round(error_rate, 6), avg_duration, score, reason),
                        )
                        if cur.rowcount > 0:
                            created += 1
                        # Mirror into canonical 007 tables (detection_incidents + detection_evidence)
                        bt_utc = bt_dt.replace(tzinfo=timezone.utc) if bt_dt.tzinfo is None else bt_dt
                        cur.execute(
                            """
                            INSERT INTO public.detection_incidents
                                (incident_key, entity_type, entity_id, start_time, end_time, error_signature, review_label, evidence_source)
                            VALUES (%s, %s, %s, %s, %s, %s, 'UNREVIEWED', %s)
                            ON CONFLICT (incident_key) DO UPDATE SET updated_at = now()
                            RETURNING incident_id
                            """,
                            (key[:150], etype, eid[:150], bt_utc, bt_utc + timedelta(minutes=15), ecode[:150] if ecode else None, det[:255]),
                        )
                        det_inc_row = cur.fetchone()
                        if det_inc_row:
                            cur.execute(
                                """
                                INSERT INTO public.detection_evidence
                                    (incident_id, candidate_id, bucket_time, entity_type, entity_id, error_signature,
                                     calls_total, technical_failures, technical_failure_rate, source_reference)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                                ON CONFLICT (candidate_id, bucket_time, entity_type, entity_id, error_signature) DO NOTHING
                                """,
                                (
                                    det_inc_row[0],
                                    det[:200],
                                    bt_utc,
                                    etype,
                                    eid[:150],
                                    (ecode or "NONE")[:150],
                                    calls_total,
                                    calls_failed,
                                    round(error_rate, 8),
                                    "public.call_timeseries",
                                ),
                            )
            conn.commit()
        return created

    def list_anomalies(
        self,
        *,
        range_key: str = "all",
        start: str | None = None,
        end: str | None = None,
        carrier: str | None = None,
        error_code: str | None = None,
        detector: str | None = None,
        classification: str | None = None,
        review_label: str | None = None,
        limit: int = 150,
    ) -> list[dict[str, Any]]:
        start_dt, end_dt = self._range_bounds(range_key, start=start, end=end)
        clauses = ["bucket_time >= %s", "bucket_time < %s"]
        args: list[Any] = [start_dt, end_dt]
        if carrier and carrier != "All":
            clauses.append("(entity_id = %s OR entity_type = 'SYSTEM')")
            args.append(carrier)
        if error_code and error_code != "All":
            clauses.append("error_code = %s")
            args.append(error_code)
        if detector and detector != "All":
            clauses.append("detector_name ILIKE %s")
            args.append(f"%{detector}%")
        if review_label and review_label != "All":
            clauses.append("review_label = %s")
            args.append(review_label)

        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    f"SELECT * FROM public.runtime_anomalies WHERE {' AND '.join(clauses)} ORDER BY bucket_time DESC, incident_id DESC LIMIT %s",
                    [*args, min(max(int(limit), 1), 500)],
                )
                rows = cur.fetchall()

        out = []
        for r in rows:
            item = _clean_row(r)
            det = str(item["detector_name"])
            cls = "UNCERTAIN" if item["review_label"] == "INCONCLUSIVE" else ("OFFICIAL_BASELINE" if det.startswith("P1_4_") else "SHADOW_ML")
            if classification and classification != "All" and cls != classification:
                continue
            b_end = _fmt_utc(r["bucket_time"] + timedelta(minutes=15))
            item["classification"] = cls
            item["bucket_end"] = b_end
            item["evidence"] = {
                "bucket_time": item["bucket_time"],
                "bucket_end": b_end,
                "calls_total": item["calls_total"],
                "calls_failed": item["calls_failed"],
                "error_rate_pct": round(float(item["error_rate"]) * 100.0, 2),
                "avg_duration_s": item["avg_duration"],
                "anomaly_score": item["anomaly_score"],
            }
            out.append(item)
        return out

    def _all_episodes_pg(self) -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]]]:
        try:
            from anomaly_detection_python.incident_episodes import group_anomalies_into_episodes
        except ImportError:
            from incident_episodes import group_anomalies_into_episodes
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM public.runtime_anomalies ORDER BY bucket_time ASC, incident_id ASC")
                raw = [_clean_row(r) for r in cur.fetchall()]
                cur.execute("SELECT * FROM public.incident_episode_state")
                lmap = {str(r["episode_key"]): _clean_row(r) for r in cur.fetchall()}
        by_id = {int(r["incident_id"]): r for r in raw}
        episodes = group_anomalies_into_episodes(raw, lifecycle_map=lmap)
        return episodes, by_id

    def list_incidents(
        self,
        *,
        severity: str | None = None,
        review_label: str | None = None,
        lifecycle_status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        episodes, _ = self._all_episodes_pg()
        out = []
        for ep in episodes:
            if severity and severity != "All" and ep["severity"] != severity:
                continue
            if review_label and review_label != "All" and ep["review_label"] != review_label:
                continue
            if lifecycle_status and lifecycle_status != "All" and ep["lifecycle_status"] != lifecycle_status:
                continue
            out.append(ep)
            if len(out) >= min(max(int(limit), 1), 500):
                break
        return out

    def incident_detail(self, incident_id: int) -> dict[str, Any]:
        episodes, by_id = self._all_episodes_pg()
        ep = next((e for e in episodes if int(incident_id) in e["member_incident_ids"]), None)
        if not ep:
            raise KeyError(f"Incident {incident_id} not found")
        member_ids = ep["member_incident_ids"]
        member_anomalies = [by_id[mid] for mid in member_ids if mid in by_id]
        start_dt = _parse_iso(ep["start_time"]).replace(tzinfo=None)
        end_dt = _parse_iso(ep["end_time"]).replace(tzinfo=None)

        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT * FROM public.runtime_anomaly_reviews WHERE incident_id = ANY(%s) ORDER BY submitted_at ASC",
                    (member_ids,),
                )
                reviews = [_clean_row(r) for r in cur.fetchall()]
                cur.execute(
                    "SELECT COUNT(*)::int AS cnt FROM public.calls_stream WHERE start_time >= %s AND start_time < %s",
                    (start_dt, end_dt),
                )
                cdr_count = int(cur.fetchone()["cnt"])
                window_summary = self._window_forensic_summary_pg(cur, start_dt, end_dt)

        timeline = [
            {
                "timestamp": ep["start_time"],
                "event": "EPISODE_STARTED",
                "detail": f"{ep['affected_buckets']} bucket(s) ({ep['duration_minutes']}m) · {ep['calls_total']} calls · {ep['calls_failed']} SIP errors",
            }
        ]
        for m in member_anomalies:
            timeline.append({
                "timestamp": m["bucket_time"],
                "event": "BUCKET_DETECTED",
                "detail": f"#{m['incident_id']} {m['detector_name']} ({m['severity']}): {m['top_reason']}",
            })
        if ep.get("acknowledged_at"):
            timeline.append({
                "timestamp": ep["acknowledged_at"],
                "event": "ACKNOWLEDGED",
                "detail": f"Claimed by {ep.get('assigned_to') or 'noc_operator'}",
            })
        for rev in reviews:
            timeline.append({
                "timestamp": rev["submitted_at"],
                "event": f"REVIEW_{rev['review_label']}",
                "detail": f"By {rev['reviewer']}: {rev['rationale'] or '(no note)'}",
            })
        if ep.get("resolved_at"):
            timeline.append({
                "timestamp": ep["resolved_at"],
                "event": "RESOLVED",
                "detail": f"Episode closed ({ep['review_label']})",
            })
        timeline.sort(key=lambda t: str(t["timestamp"]))
        root_cause = build_root_cause_analysis(ep, window_summary)
        return {
            **ep,
            "bucket_end": ep["end_time"],
            "related_cdr_count": cdr_count,
            "window_summary": window_summary,
            "root_cause": root_cause,
            "member_anomalies": member_anomalies,
            "reviews": reviews,
            "timeline": timeline,
        }

    def _window_forensic_summary_pg(self, cur, start_dt: datetime, end_dt: datetime) -> dict[str, Any]:
        tech_list = list(TECHNICAL_FAILURE_RESULTS)
        conn_list = list(CONNECTED_RESULTS)
        biz_list = list(BUSINESS_FAILURE_RESULTS)
        cur.execute(
            """
            SELECT
                COUNT(*)::int AS calls_total,
                COUNT(*) FILTER (WHERE result_code = 'ANSWERED')::int AS calls_answered,
                COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS calls_connected,
                COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS technical_failures,
                COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS business_failures,
                COUNT(*) FILTER (WHERE duration <= 10)::int AS short_calls_le_10s,
                COALESCE(ROUND(AVG(duration)::numeric, 2), 0) AS avg_duration_s,
                COUNT(DISTINCT employee_id)::int AS active_agents
            FROM public.calls_stream
            WHERE start_time >= %s AND start_time < %s
            """,
            (conn_list, tech_list, biz_list, start_dt, end_dt),
        )
        s = cur.fetchone() or {}
        total = int(s.get("calls_total") or 0)
        answered = int(s.get("calls_answered") or 0)
        connected = int(s.get("calls_connected") or 0)
        tech_fail = int(s.get("technical_failures") or 0)
        biz_fail = int(s.get("business_failures") or 0)
        short_calls = int(s.get("short_calls_le_10s") or 0)

        cur.execute(
            """
            SELECT
                COALESCE(carrier, 'UNKNOWN') AS carrier,
                COUNT(*)::int AS calls_total,
                COUNT(*) FILTER (WHERE result_code = 'ANSWERED')::int AS calls_answered,
                COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS technical_failures
            FROM public.calls_stream
            WHERE start_time >= %s AND start_time < %s
            GROUP BY 1
            ORDER BY calls_total DESC
            """,
            (tech_list, start_dt, end_dt),
        )
        carriers = []
        for r in cur.fetchall():
            ct = int(r["calls_total"] or 0)
            ca = int(r["calls_answered"] or 0)
            cf = int(r["technical_failures"] or 0)
            carriers.append({
                "carrier": str(r["carrier"]),
                "calls_total": ct,
                "calls_answered": ca,
                "technical_failures": cf,
                "asr_pct": round(100.0 * ca / ct, 1) if ct else 0.0,
                "failure_rate_pct": round(100.0 * cf / ct, 2) if ct else 0.0,
            })

        cur.execute(
            """
            SELECT
                result_code AS error_code,
                COALESCE(carrier, 'UNKNOWN') AS carrier,
                COUNT(*)::int AS count
            FROM public.calls_stream
            WHERE start_time >= %s AND start_time < %s
              AND result_code = ANY(%s)
            GROUP BY 1, 2
            ORDER BY count DESC
            LIMIT 10
            """,
            (start_dt, end_dt, tech_list),
        )
        sip_errors = [
            {"error_code": str(r["error_code"]), "carrier": str(r["carrier"]), "count": int(r["count"])}
            for r in cur.fetchall()
        ]

        cur.execute(
            """
            SELECT
                cs.campaign_id,
                COALESCE(c.campaign_name, CONCAT('Campaign #', cs.campaign_id)) AS campaign_name,
                COUNT(*)::int AS calls_total,
                COUNT(*) FILTER (WHERE cs.result_code = 'ANSWERED')::int AS calls_answered,
                COUNT(*) FILTER (WHERE cs.result_code = ANY(%s))::int AS technical_failures
            FROM public.calls_stream cs
            LEFT JOIN public.campaigns c ON c.campaign_id = cs.campaign_id
            WHERE cs.start_time >= %s AND cs.start_time < %s
              AND cs.campaign_id IS NOT NULL
            GROUP BY 1, 2
            ORDER BY calls_total DESC
            LIMIT 5
            """,
            (tech_list, start_dt, end_dt),
        )
        campaigns = []
        for r in cur.fetchall():
            ct = int(r["calls_total"] or 0)
            ca = int(r["calls_answered"] or 0)
            campaigns.append({
                "campaign_id": int(r["campaign_id"]),
                "campaign_name": str(r["campaign_name"]),
                "calls_total": ct,
                "technical_failures": int(r["technical_failures"] or 0),
                "asr_pct": round(100.0 * ca / ct, 1) if ct else 0.0,
            })

        cur.execute(
            """
            SELECT
                cs.employee_id,
                COALESCE(e.employee_code, CONCAT('EMP', cs.employee_id)) AS employee_code,
                COALESCE(e.full_name, CONCAT('Employee #', cs.employee_id)) AS full_name,
                COUNT(*)::int AS calls_total,
                COUNT(*) FILTER (WHERE cs.result_code = 'ANSWERED')::int AS calls_answered,
                COUNT(*) FILTER (WHERE cs.result_code = ANY(%s))::int AS technical_failures,
                COUNT(*) FILTER (WHERE cs.duration <= 10)::int AS short_calls,
                COALESCE(ROUND(AVG(cs.duration)::numeric, 1), 0) AS avg_duration_s
            FROM public.calls_stream cs
            LEFT JOIN public.employees e ON e.employee_id = cs.employee_id
            WHERE cs.start_time >= %s AND cs.start_time < %s
              AND cs.employee_id IS NOT NULL
            GROUP BY 1, 2, 3
            ORDER BY calls_total DESC
            LIMIT 5
            """,
            (tech_list, start_dt, end_dt),
        )
        employees = []
        for r in cur.fetchall():
            et = int(r["calls_total"] or 0)
            ea = int(r["calls_answered"] or 0)
            es = int(r["short_calls"] or 0)
            employees.append({
                "employee_id": int(r["employee_id"]),
                "employee_code": str(r["employee_code"]),
                "full_name": str(r["full_name"]),
                "calls_total": et,
                "technical_failures": int(r["technical_failures"] or 0),
                "asr_pct": round(100.0 * ea / et, 1) if et else 0.0,
                "avg_duration_s": float(r["avg_duration_s"] or 0.0),
                "short_call_ratio_pct": round(100.0 * es / et, 1) if et else 0.0,
            })

        cur.execute(
            """
            SELECT call_id, start_time, COALESCE(carrier, 'UNKNOWN') AS carrier,
                   result_code, COALESCE(duration, 0)::int AS duration,
                   employee_id, campaign_id
            FROM public.calls_stream
            WHERE start_time >= %s AND start_time < %s
            ORDER BY
                (result_code = ANY(%s)) DESC,
                (duration <= 10) DESC,
                start_time DESC
            LIMIT 5
            """,
            (start_dt, end_dt, tech_list),
        )
        sample_cdrs = [
            {
                "call_id": int(r["call_id"]),
                "start_time": _fmt_utc(r["start_time"]),
                "carrier": str(r["carrier"]),
                "result_code": str(r["result_code"]),
                "duration": int(r["duration"]),
                "employee_id": int(r["employee_id"]) if r["employee_id"] is not None else None,
                "campaign_id": int(r["campaign_id"]) if r["campaign_id"] is not None else None,
            }
            for r in cur.fetchall()
        ]

        cur.execute(
            """
            SELECT candidate_id, entity_type, entity_id, metric, error_signature, state, first_detected_at, last_observed_at
            FROM public.detection_shadow_alerts
            WHERE first_detected_at < %s AND last_observed_at >= %s
            ORDER BY first_detected_at DESC
            LIMIT 15
            """,
            (end_dt + timedelta(minutes=5), start_dt - timedelta(minutes=5)),
        )
        shadow_signals = [_clean_row(r) for r in cur.fetchall()]

        return {
            "window_start": _fmt_utc(start_dt),
            "window_end": _fmt_utc(end_dt),
            "calls_total": total,
            "calls_answered": answered,
            "calls_connected": connected,
            "technical_failures": tech_fail,
            "business_failures": biz_fail,
            "short_calls_le_10s": short_calls,
            "short_call_ratio_pct": round(100.0 * short_calls / total, 1) if total else 0.0,
            "asr_pct": round(100.0 * answered / total, 2) if total else 0.0,
            "connection_rate_pct": round(100.0 * connected / total, 2) if total else 0.0,
            "failure_rate_pct": round(100.0 * tech_fail / total, 2) if total else 0.0,
            "avg_duration_s": round(float(s.get("avg_duration_s") or 0.0), 2),
            "active_agents": int(s.get("active_agents") or 0),
            "carriers": carriers,
            "sip_errors": sip_errors,
            "campaigns": campaigns,
            "employees": employees,
            "sample_cdrs": sample_cdrs,
            "shadow_signals": shadow_signals,
        }

    def anomaly_window_context(self, incident_id: int) -> dict[str, Any]:
        """Exact 15-minute bucket forensic summary and single-bucket review state."""
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM public.runtime_anomalies WHERE incident_id = %s", (int(incident_id),))
                row = cur.fetchone()
                if not row:
                    raise KeyError(f"Anomaly {incident_id} not found")
                item = _clean_row(row)
                b_start = row["bucket_time"]
                if b_start.tzinfo is not None:
                    b_start = b_start.astimezone(timezone.utc).replace(tzinfo=None)
                b_end = b_start + timedelta(minutes=15)
                det = str(item["detector_name"])
                item["classification"] = (
                    "UNCERTAIN"
                    if item["review_label"] == "INCONCLUSIVE"
                    else ("OFFICIAL_BASELINE" if det.startswith("P1_4_") else "SHADOW_ML")
                )
                item["bucket_end"] = _fmt_utc(b_end)
                item["evidence"] = {
                    "bucket_time": item["bucket_time"],
                    "bucket_end": item["bucket_end"],
                    "calls_total": item["calls_total"],
                    "calls_failed": item["calls_failed"],
                    "error_rate_pct": round(float(item["error_rate"]) * 100.0, 2),
                    "avg_duration_s": item["avg_duration"],
                    "anomaly_score": item["anomaly_score"],
                }
                window_summary = self._window_forensic_summary_pg(cur, b_start, b_end)
                cur.execute(
                    "SELECT * FROM public.runtime_anomaly_reviews WHERE incident_id = %s ORDER BY submitted_at DESC LIMIT 10",
                    (int(incident_id),),
                )
                reviews = [_clean_row(r) for r in cur.fetchall()]

        episodes, by_id = self._all_episodes_pg()
        ep = next((e for e in episodes if int(incident_id) in e["member_incident_ids"]), None)
        parent_episode = None
        if ep:
            mids = ep["member_incident_ids"]
            reviewed_buckets = sum(
                1 for mid in mids if str(by_id.get(mid, {}).get("review_label", "UNREVIEWED")) in {"CONFIRMED", "FALSE_POSITIVE"}
            )
            parent_episode = {
                "incident_id": ep["incident_id"],
                "episode_key": ep["episode_key"],
                "lifecycle_status": ep["lifecycle_status"],
                "affected_buckets": ep["affected_buckets"],
                "duration_minutes": ep["duration_minutes"],
                "reviewed_buckets": reviewed_buckets,
                "member_incident_ids": mids,
            }
        root_cause = build_root_cause_analysis(item, window_summary)
        return {
            **item,
            "window_summary": window_summary,
            "root_cause": root_cause,
            "reviews": reviews,
            "parent_episode": parent_episode,
        }

    def submit_anomaly_review(
        self,
        incident_id: int,
        *,
        review_label: str,
        reviewer: str = "noc_operator",
        rationale: str = "",
    ) -> dict[str, Any]:
        """Review ONLY this single 15m anomaly bucket; sync parent episode lifecycle logically."""
        if review_label not in {"CONFIRMED", "FALSE_POSITIVE", "INCONCLUSIVE"}:
            raise ValueError(f"Unsupported review_label={review_label}")
        episodes, by_id = self._all_episodes_pg()
        if int(incident_id) not in by_id:
            raise KeyError(f"Anomaly {incident_id} not found")
        ep = next((e for e in episodes if int(incident_id) in e["member_incident_ids"]), None)

        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "INSERT INTO public.runtime_anomaly_reviews (incident_id, review_label, reviewer, rationale) VALUES (%s, %s, %s, %s)",
                    (int(incident_id), review_label, reviewer, rationale),
                )
                cur.execute(
                    "UPDATE public.runtime_anomalies SET review_label = %s, updated_at = now() WHERE incident_id = %s RETURNING *",
                    (review_label, int(incident_id)),
                )
                urow = _clean_row(cur.fetchone())

                # Mirror into canonical 007 tables for this exact bucket
                inc_key = str(urow.get("incident_key") or "")[:150]
                if inc_key:
                    cur.execute(
                        "UPDATE public.detection_incidents SET review_label = %s, updated_at = now() WHERE incident_key = %s RETURNING incident_id",
                        (review_label, inc_key),
                    )
                    det_row = cur.fetchone()
                    if det_row:
                        idem_key = f"rev|{det_row['incident_id']}|{review_label}|{reviewer}|{int(time.time() * 1000)}"[:200]
                        cur.execute(
                            """
                            INSERT INTO public.detection_reviews
                                (incident_id, candidate_id, review_label, reviewer_reference, rationale, idempotency_key)
                            VALUES (%s, %s, %s, %s, %s, %s)
                            ON CONFLICT (idempotency_key) DO NOTHING
                            """,
                            (
                                det_row["incident_id"],
                                str(urow.get("detector_name") or "")[:200],
                                review_label,
                                reviewer[:150],
                                rationale,
                                idem_key,
                            ),
                        )

                # Sync parent Episode lifecycle: RESOLVED only if ALL member buckets are finalized
                if ep:
                    cur.execute(
                        "SELECT review_label FROM public.runtime_anomalies WHERE incident_id = ANY(%s)",
                        (ep["member_incident_ids"],),
                    )
                    labels = [str(r["review_label"]) for r in cur.fetchall()]
                    all_final = bool(labels) and all(lbl in {"CONFIRMED", "FALSE_POSITIVE"} for lbl in labels)
                    next_life = "RESOLVED" if all_final else "ACKNOWLEDGED"
                    cur.execute(
                        """
                        INSERT INTO public.incident_episode_state
                            (episode_key, lifecycle_status, assigned_to, acknowledged_at, resolved_at, updated_at)
                        VALUES (%s, %s, %s, now(), CASE WHEN %s = 'RESOLVED' THEN now() ELSE NULL END, now())
                        ON CONFLICT (episode_key) DO UPDATE SET
                            lifecycle_status = EXCLUDED.lifecycle_status,
                            assigned_to = COALESCE(EXCLUDED.assigned_to, incident_episode_state.assigned_to),
                            acknowledged_at = COALESCE(incident_episode_state.acknowledged_at, now()),
                            resolved_at = CASE WHEN EXCLUDED.lifecycle_status = 'RESOLVED' THEN now() ELSE NULL END,
                            updated_at = now()
                        """,
                        (ep["episode_key"], next_life, reviewer[:100], next_life),
                    )
            conn.commit()
        return self.anomaly_window_context(int(incident_id))

    def update_incident_lifecycle(
        self,
        incident_id: int,
        *,
        action: str,
        actor: str = "noc_operator",
        note: str = "",
    ) -> dict[str, Any]:
        if action not in {"ACKNOWLEDGE", "RESOLVE", "REOPEN"}:
            raise ValueError(f"Unsupported lifecycle action={action}")
        episodes, _ = self._all_episodes_pg()
        ep = next((e for e in episodes if int(incident_id) in e["member_incident_ids"]), None)
        if not ep:
            raise KeyError(f"Incident {incident_id} not found")
        next_status = "ACKNOWLEDGED" if action == "ACKNOWLEDGE" else ("RESOLVED" if action == "RESOLVE" else "OPEN")
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.incident_episode_state
                        (episode_key, lifecycle_status, assigned_to, acknowledged_at, resolved_at, updated_at)
                    VALUES (
                        %s, %s, %s,
                        CASE WHEN %s IN ('ACKNOWLEDGED', 'RESOLVED') THEN now() ELSE NULL END,
                        CASE WHEN %s = 'RESOLVED' THEN now() ELSE NULL END,
                        now()
                    )
                    ON CONFLICT (episode_key) DO UPDATE SET
                        lifecycle_status = EXCLUDED.lifecycle_status,
                        assigned_to = COALESCE(EXCLUDED.assigned_to, incident_episode_state.assigned_to),
                        acknowledged_at = CASE
                            WHEN EXCLUDED.lifecycle_status = 'OPEN' THEN NULL
                            ELSE COALESCE(incident_episode_state.acknowledged_at, now())
                        END,
                        resolved_at = CASE
                            WHEN EXCLUDED.lifecycle_status = 'RESOLVED' THEN now()
                            ELSE NULL
                        END,
                        updated_at = now()
                    """,
                    (ep["episode_key"], next_status, actor[:100], next_status, next_status),
                )
            conn.commit()
        return self.incident_detail(ep["incident_id"])

    def submit_incident_review(self, incident_id: int, *, review_label: str, reviewer: str = "noc_operator", rationale: str = "") -> dict[str, Any]:
        if review_label not in {"CONFIRMED", "FALSE_POSITIVE", "INCONCLUSIVE"}:
            raise ValueError(f"Unsupported review_label={review_label}")
        episodes, _ = self._all_episodes_pg()
        ep = next((e for e in episodes if int(incident_id) in e["member_incident_ids"]), None)
        if not ep:
            raise KeyError(f"Incident {incident_id} not found")
        member_ids = ep["member_incident_ids"]
        next_life = "RESOLVED" if review_label in {"CONFIRMED", "FALSE_POSITIVE"} else "ACKNOWLEDGED"

        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # Record one review on the representative incident_id (with episode note)
                cur.execute(
                    "INSERT INTO public.runtime_anomaly_reviews (incident_id, review_label, reviewer, rationale) VALUES (%s, %s, %s, %s)",
                    (ep["incident_id"], review_label, reviewer, rationale),
                )
                # Propagate verdict across ALL member anomaly buckets in this episode!
                cur.execute(
                    "UPDATE public.runtime_anomalies SET review_label = %s, updated_at = now() WHERE incident_id = ANY(%s) RETURNING *",
                    (review_label, member_ids),
                )
                updated_rows = [_clean_row(r) for r in cur.fetchall()]
                cur.execute(
                    """
                    INSERT INTO public.incident_episode_state
                        (episode_key, lifecycle_status, assigned_to, acknowledged_at, resolved_at, updated_at)
                    VALUES (%s, %s, %s, now(), CASE WHEN %s = 'RESOLVED' THEN now() ELSE NULL END, now())
                    ON CONFLICT (episode_key) DO UPDATE SET
                        lifecycle_status = EXCLUDED.lifecycle_status,
                        assigned_to = COALESCE(EXCLUDED.assigned_to, incident_episode_state.assigned_to),
                        acknowledged_at = COALESCE(incident_episode_state.acknowledged_at, now()),
                        resolved_at = CASE WHEN EXCLUDED.lifecycle_status = 'RESOLVED' THEN now() ELSE incident_episode_state.resolved_at END,
                        updated_at = now()
                    """,
                    (ep["episode_key"], next_life, reviewer[:100], next_life),
                )
                # Mirror review into canonical 007 tables (detection_incidents + detection_reviews)
                for urow in updated_rows:
                    inc_key = str(urow.get("incident_key") or "")[:150]
                    if not inc_key:
                        continue
                    cur.execute(
                        "UPDATE public.detection_incidents SET review_label = %s, updated_at = now() WHERE incident_key = %s RETURNING incident_id",
                        (review_label, inc_key),
                    )
                    det_row = cur.fetchone()
                    if det_row:
                        idem_key = f"rev|{det_row['incident_id']}|{review_label}|{reviewer}|{int(time.time() * 1000)}"[:200]
                        cur.execute(
                            """
                            INSERT INTO public.detection_reviews
                                (incident_id, candidate_id, review_label, reviewer_reference, rationale, idempotency_key)
                            VALUES (%s, %s, %s, %s, %s, %s)
                            ON CONFLICT (idempotency_key) DO NOTHING
                            """,
                            (
                                det_row["incident_id"],
                                str(urow.get("detector_name") or "")[:200],
                                review_label,
                                reviewer[:150],
                                rationale,
                                idem_key,
                            ),
                        )
            conn.commit()
        return self.incident_detail(ep["incident_id"])

    # ------------------------------------------------------------------
    # ML, Drift, Governance, Data Quality & System Health (PostgreSQL)
    # ------------------------------------------------------------------
    def adaptation_governance(self) -> dict[str, Any]:
        with self._connect() as conn:
            with conn.cursor() as cur_p:
                active_ver, active_profiles = self._active_hour_profiles(cur_p)
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT bucket_time, calls_total, calls_connected, calls_failed, avg_duration
                    FROM public.call_timeseries WHERE is_imputed = false ORDER BY bucket_time ASC
                    """
                )
                ts_rows = cur.fetchall()
                cur.execute("SELECT bucket_time, review_label FROM public.runtime_anomalies WHERE review_label IN ('CONFIRMED','FALSE_POSITIVE')")
                rev_rows = cur.fetchall()
                cur.execute(
                    "SELECT version, parent_version, status, hour_profiles_json, adapted_hours_json, evaluation_json, updated_at FROM public.baseline_versions ORDER BY created_at DESC"
                )
                versions = [
                    {
                        "version": r["version"],
                        "parent_version": r["parent_version"],
                        "status": r["status"],
                        "adapted_hours": r["adapted_hours_json"] if isinstance(r["adapted_hours_json"], list) else json.loads(r["adapted_hours_json"]),
                        "hour_profiles": r["hour_profiles_json"] if isinstance(r["hour_profiles_json"], dict) else json.loads(r["hour_profiles_json"]),
                        "evaluation": (
                            r["evaluation_json"]
                            if isinstance(r["evaluation_json"], dict) or r["evaluation_json"] is None
                            else json.loads(r["evaluation_json"])
                        ),
                        "updated_at": _fmt_utc(r["updated_at"]),
                    }
                    for r in cur.fetchall()
                ]

        confirmed_buckets = {_fmt_utc(r["bucket_time"]) for r in rev_rows if r["review_label"] == "CONFIRMED"}
        fp_by_hour: dict[int, int] = defaultdict(int)
        conf_by_hour: dict[int, int] = defaultdict(int)
        for r in rev_rows:
            h = r["bucket_time"].hour
            if r["review_label"] == "FALSE_POSITIVE": fp_by_hour[h] += 1
            else: conf_by_hour[h] += 1

        stream_rows = []
        for r in ts_rows:
            total = int(r["calls_total"])
            if total <= 0:
                continue
            bt = _fmt_utc(r["bucket_time"])
            stream_rows.append({
                "bucket_time": bt, "scope": "SYSTEM", "entity_id": "SYSTEM", "hour": r["bucket_time"].hour,
                "total_calls": float(total), "technical_failure_rate": int(r["calls_failed"]) / total,
                "connection_rate": int(r["calls_connected"]) / total, "avg_duration_seconds": float(r["avg_duration"] or 0.0),
                "confirmed_anomaly": bt in confirmed_buckets, "label_status": "CONFIRMED" if bt in confirmed_buckets else "UNREVIEWED",
            })

        adwin = TimeConditionedADWIN(delta=0.05, min_subwindow=4)
        drift_outputs = adwin.evaluate_rows(stream_rows)
        slot_summary = adwin.slot_summary()
        controller_decisions = []
        approved_post_drift: dict[int, list[dict[str, Any]]] = {}

        for hour in sorted({r["hour"] for r in stream_rows}):
            slot_drift = [row for row in drift_outputs if row["hour"] == hour]
            clean = [row for row in stream_rows if row["hour"] == hour and not row["confirmed_anomaly"]]
            recent_days = sorted({row["bucket_time"][:10] for row in clean})[-5:]
            post = [row for row in clean if row["bucket_time"][:10] in recent_days]
            dec = assess_slot_adaptation(
                slot_drift, post, hour=hour, min_sustained_days=3,
                noc_false_positive_reviews=fp_by_hour.get(hour, 0),
                noc_confirmed_anomaly_reviews=conf_by_hour.get(hour, 0),
            )
            dec["has_drift"] = bool(slot_summary.get(f"SYSTEM:SYSTEM:h{hour:02d}", {}).get("has_drift", False))
            dec["current_mean_calls"] = float(active_profiles.get(str(hour), {}).get("mean", 0.0))
            dec["recent_mean_calls"] = round(sum(x["total_calls"] for x in post) / len(post), 1) if post else 0.0
            controller_decisions.append(dec)
            if dec["action"] == "RECOMMEND_REVIEW" and len(post) >= 2:
                approved_post_drift[hour] = post

        shadow_candidate_summary = None
        if approved_post_drift:
            hours_tag = "_".join(f"h{h:02d}" for h in sorted(approved_post_drift))
            cand = build_time_slot_candidate(active_profiles, approved_post_drift, parent_version=active_ver, candidate_version=f"{active_ver}_shadow_{hours_tag}")
            holdout_days = sorted({row["bucket_time"][:10] for row in stream_rows})[-2:]
            holdout_rows = [{**row, "label": bool(row["confirmed_anomaly"] or row["technical_failure_rate"] >= 0.20 or (row["total_calls"] >= 50 and row["avg_duration_seconds"] <= 5.0))} for row in stream_rows if row["bucket_time"][:10] in holdout_days]
            eval_res = evaluate_time_slot_candidate(cand, active_profiles, holdout_rows, controller_action="RECOMMEND_REVIEW")
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO public.baseline_versions
                            (version, parent_version, status, hour_profiles_json, adapted_hours_json, evaluation_json)
                        VALUES (%s, %s, 'SHADOW', %s::jsonb, %s::jsonb, %s::jsonb)
                        ON CONFLICT (version) DO UPDATE SET
                            hour_profiles_json=EXCLUDED.hour_profiles_json,
                            adapted_hours_json=EXCLUDED.adapted_hours_json,
                            evaluation_json=EXCLUDED.evaluation_json,
                            updated_at=now()
                        """,
                        (cand.candidate_id, active_ver, json.dumps(cand.hour_profiles), json.dumps(list(cand.adapted_hours)), json.dumps(eval_res)),
                    )
                    # Mirror shadow candidate into canonical 009 table (model_adaptation_state)
                    cur.execute(
                        """
                        INSERT INTO public.model_adaptation_state
                            (candidate_id, parent_model, algorithm, feature_name, window_size,
                             controller_action, evaluation_status, recommendation, accepted,
                             model_update, threshold_update, candidate_payload, evaluation_payload, provenance)
                        VALUES (%s, %s, 'TIME_SLOT_ADWIN_SHADOW', 'calls_total', %s,
                                'RECOMMEND_REVIEW', %s, %s, %s, false, false, %s::jsonb, %s::jsonb, %s::jsonb)
                        ON CONFLICT (candidate_id) DO UPDATE SET
                            evaluation_status=EXCLUDED.evaluation_status,
                            recommendation=EXCLUDED.recommendation,
                            accepted=EXCLUDED.accepted,
                            candidate_payload=EXCLUDED.candidate_payload,
                            evaluation_payload=EXCLUDED.evaluation_payload,
                            updated_at=now()
                        """,
                        (
                            cand.candidate_id[:128],
                            active_ver[:128],
                            len(stream_rows),
                            str(eval_res.get("status", "EVALUATED"))[:32],
                            str(eval_res.get("recommendation", "SHADOW_REVIEW"))[:64],
                            bool(eval_res.get("accepted", False)),
                            json.dumps({"adapted_hours": list(cand.adapted_hours), "hour_profiles": cand.hour_profiles}),
                            json.dumps(eval_res),
                            json.dumps({"mode": "SHADOW_ONLY", "source": "public.call_timeseries"}),
                        ),
                    )
                conn.commit()
            shadow_candidate_summary = {
                "candidate_id": cand.candidate_id,
                "parent_version": active_ver,
                "adapted_hours": list(cand.adapted_hours),
                "hour_profiles": {str(h): cand.hour_profiles[str(h)] for h in cand.adapted_hours},
                "evaluation": eval_res,
            }
            # Refresh versions list so newly inserted/updated shadow candidate is immediately visible
            with self._connect() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(
                        "SELECT version, parent_version, status, hour_profiles_json, adapted_hours_json, evaluation_json, updated_at FROM public.baseline_versions ORDER BY created_at DESC"
                    )
                    versions = [
                        {
                            "version": r["version"],
                            "parent_version": r["parent_version"],
                            "status": r["status"],
                            "adapted_hours": r["adapted_hours_json"] if isinstance(r["adapted_hours_json"], list) else json.loads(r["adapted_hours_json"]),
                            "hour_profiles": r["hour_profiles_json"] if isinstance(r["hour_profiles_json"], dict) else json.loads(r["hour_profiles_json"]),
                            "evaluation": (
                                r["evaluation_json"]
                                if isinstance(r["evaluation_json"], dict) or r["evaluation_json"] is None
                                else json.loads(r["evaluation_json"])
                            ),
                            "updated_at": _fmt_utc(r["updated_at"]),
                        }
                        for r in cur.fetchall()
                    ]

        # Mirror ADWIN time-slot checkpoints into canonical 010 table (adwin_signal_checkpoint)
        if slot_summary:
            latest_bt = _parse_iso(stream_rows[-1]["bucket_time"]) if stream_rows else datetime.now(timezone.utc)
            with self._connect() as conn:
                with conn.cursor() as cur:
                    for slot_key, state_obj in slot_summary.items():
                        cur.execute(
                            """
                            INSERT INTO public.adwin_signal_checkpoint
                                (signal_name, detector_version, state_version, last_event_time, state, revision, mode)
                            VALUES (%s, 'adwin_time_slot_v1', 'ad5.adwin.state.v1', %s, %s::jsonb, 1, 'SHADOW_ONLY')
                            ON CONFLICT (signal_name, detector_version) DO UPDATE SET
                                last_event_time=EXCLUDED.last_event_time,
                                state=EXCLUDED.state,
                                revision=adwin_signal_checkpoint.revision + 1,
                                updated_at=now()
                            """,
                            (slot_key[:64], latest_bt, json.dumps(state_obj, default=str)),
                        )
                conn.commit()

        return {
            "active_version": active_ver,
            "active_hour_profiles": active_profiles,
            "slot_decisions": controller_decisions,
            "shadow_candidate": shadow_candidate_summary,
            "versions": versions,
            "mode": "HUMAN_IN_THE_LOOP_SHADOW",
        }

    def apply_governance_decision(self, version: str, *, action: str) -> dict[str, Any]:
        if action not in {"PROMOTE", "ROLLBACK"}:
            raise ValueError("action must be PROMOTE or ROLLBACK")
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM public.baseline_versions WHERE version = %s", (version,))
                target = cur.fetchone()
                if not target:
                    raise KeyError(f"Baseline version {version} not found")
                if action == "PROMOTE":
                    cur.execute("UPDATE public.baseline_versions SET status='ARCHIVED', updated_at=now() WHERE status='ACTIVE'")
                    cur.execute("UPDATE public.baseline_versions SET status='ACTIVE', updated_at=now() WHERE version=%s", (version,))
                else:
                    rb = target["parent_version"] or "baseline_v1"
                    cur.execute("UPDATE public.baseline_versions SET status='ROLLED_BACK', updated_at=now() WHERE version=%s", (version,))
                    cur.execute("UPDATE public.baseline_versions SET status='ACTIVE', updated_at=now() WHERE version=%s", (rb,))
            with conn.cursor() as cur2:
                active_ver, _ = self._active_hour_profiles(cur2)
            conn.commit()
        return {"status": "OK", "action": action, "active_version": active_ver}

    def run_early_and_shadow_detection(self, *, limit_cdrs: int = 12000, limit_buckets: int = 300) -> dict[str, Any]:
        """Run live 1m/5m/15m Early Shadow Detection + AD2 Dynamic + HST Shadow and persist to PG 008 tables."""
        try:
            from anomaly_detection_python.early_detection_shadow import (
                evaluate_early_windows,
                evaluate_live_ad2_and_hst,
                persist_shadow_observations_pg,
            )
        except ImportError:
            from early_detection_shadow import (
                evaluate_early_windows,
                evaluate_live_ad2_and_hst,
                persist_shadow_observations_pg,
            )

        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT call_id, start_time, end_time, duration, result_code, carrier, employee_id, campaign_id
                    FROM public.calls_stream
                    WHERE start_time IS NOT NULL
                    ORDER BY start_time DESC, call_id DESC
                    LIMIT %s
                    """,
                    (limit_cdrs,),
                )
                raw_cdrs = list(reversed(cur.fetchall()))
                cur.execute(
                    """
                    SELECT bucket_time, calls_total, calls_connected, calls_failed, avg_duration, is_imputed
                    FROM public.call_timeseries
                    WHERE is_imputed = false
                    ORDER BY bucket_time ASC
                    LIMIT %s
                    """,
                    (limit_buckets,),
                )
                ts_rows = cur.fetchall()
                cur.execute(
                    """
                    SELECT
                        date_trunc('hour', start_time)
                          + floor(extract(minute FROM start_time) / 15.0) * interval '15 minutes' AS bucket_time,
                        carrier,
                        COUNT(*) AS calls_total,
                        COUNT(*) FILTER (
                            WHERE result_code IN (
                                '503_CONGESTION','500_SERVER_ERROR','504_GATEWAY_TIMEOUT',
                                '429_TOO_MANY_REQUESTS','408_REQUEST_TIMEOUT'
                            )
                        ) AS calls_failed
                    FROM public.calls_stream
                    WHERE start_time IS NOT NULL AND carrier IS NOT NULL
                    GROUP BY 1, 2
                    ORDER BY 1 ASC, 2 ASC
                    """,
                )
                carrier_ts_rows = cur.fetchall()

            early_res = evaluate_early_windows(raw_cdrs)
            shadow_ml_res = evaluate_live_ad2_and_hst(ts_rows, carrier_bucket_rows=carrier_ts_rows)
            latest_evt = raw_cdrs[-1]["start_time"] if raw_cdrs else None
            persisted = persist_shadow_observations_pg(
                conn,
                early_result=early_res,
                shadow_ml_result=shadow_ml_res,
                latest_event_time=latest_evt,
            )
        return {
            **persisted,
            "accepted_cdrs": early_res["accepted_cdrs"],
            "window_counts": early_res["window_counts"],
            "eval_duration_ms": early_res["eval_duration_ms"],
        }

    def early_shadow_overview(self, *, window_minutes: int | None = None, limit: int = 150) -> dict[str, Any]:
        """Read live 1m/5m/15m early shadow states, alerts, and E2E latency from PG 008 tables."""
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT COUNT(*)::int AS cnt FROM public.detection_shadow_state")
                has_states = int(cur.fetchone()["cnt"])
            if has_states == 0:
                # Bootstrap once from existing PostgreSQL data so shadow tables are never empty
                try:
                    self.run_early_and_shadow_detection()
                except Exception:
                    pass

            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT candidate_id, COUNT(*)::int AS total,
                           COUNT(*) FILTER (WHERE state = 'OPEN')::int AS open_cnt
                    FROM public.detection_shadow_alerts
                    GROUP BY candidate_id
                    """
                )
                by_cand = {str(r["candidate_id"]): {"total": int(r["total"]), "open": int(r["open_cnt"])} for r in cur.fetchall()}

                clauses = []
                args: list[Any] = []
                if window_minutes in (1, 5, 15):
                    clauses.append("candidate_id = %s")
                    args.append(f"EARLY_{window_minutes}M_SHADOW")
                where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
                cur.execute(
                    f"""
                    SELECT alert_key, entity_type, entity_id, metric, error_signature, candidate_id,
                           state, first_detected_at, last_observed_at, recovered_at
                    FROM public.detection_shadow_alerts
                    {where_sql}
                    ORDER BY first_detected_at DESC
                    LIMIT %s
                    """,
                    [*args, min(max(int(limit), 1), 500)],
                )
                alerts = [_clean_row(r) for r in cur.fetchall()]

                cur.execute(
                    """
                    SELECT state_key, entity_type, entity_id, metric, evaluation_version,
                           last_evaluation_id, state, persistence_streak, recovery_streak,
                           bucket_time, updated_at
                    FROM public.detection_shadow_state
                    ORDER BY updated_at DESC, state_key ASC
                    LIMIT 100
                    """
                )
                states = [_clean_row(r) for r in cur.fetchall()]

                cur.execute(
                    """
                    SELECT COUNT(*)::int AS sample_count,
                           COALESCE(ROUND((PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (detection_evaluation_at - processed_at)) * 1000.0))::numeric, 2), 0.0) AS eval_p50_ms,
                           COALESCE(ROUND((PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (detection_evaluation_at - processed_at)) * 1000.0))::numeric, 2), 0.0) AS eval_p95_ms,
                           MAX(recorded_at) AS last_recorded_at
                    FROM public.detection_latency_samples
                    WHERE detection_evaluation_at IS NOT NULL AND processed_at IS NOT NULL
                    """
                )
                lat_row = cur.fetchone()

        return {
            "mode": "SHADOW_ONLY",
            "counts_by_candidate": by_cand,
            "summary": {
                "early_1m": by_cand.get("EARLY_1M_SHADOW", {"total": 0, "open": 0}),
                "early_5m": by_cand.get("EARLY_5M_SHADOW", {"total": 0, "open": 0}),
                "early_15m": by_cand.get("EARLY_15M_SHADOW", {"total": 0, "open": 0}),
                "ad2_dynamic": by_cand.get("AD2_DYNAMIC", {"total": 0, "open": 0}),
                "hst_shadow": by_cand.get("HST_RUNTIME_SHADOW", {"total": 0, "open": 0}),
            },
            "latency": {
                "sample_count": int(lat_row["sample_count"] or 0),
                "eval_p50_ms": float(lat_row["eval_p50_ms"] or 0.0),
                "eval_p95_ms": float(lat_row["eval_p95_ms"] or 0.0),
                "last_recorded_at": _fmt_utc(lat_row["last_recorded_at"]) if lat_row["last_recorded_at"] else None,
            },
            "states": states,
            "alerts": alerts,
        }

    def ml_detectors_overview(self) -> dict[str, Any]:
        ev_dir = Path(__file__).resolve().parent.parent / "p1_8_evidence"
        def _load(name: str):
            p = ev_dir / name
            try: return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
            except Exception: return None

        comp = _load("comparative_detection_audit.json") or {}
        ad3_mat = _load("ad3_scenario_matrix.json") or {}
        ad5_slot = _load("ad5_time_slot_adaptation_eval.json") or {}
        early_ov = self.early_shadow_overview(limit=30)

        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT detector_name, COUNT(*)::int FROM public.runtime_anomalies GROUP BY detector_name")
                det_counts = {str(r[0]): int(r[1]) for r in cur.fetchall()}
                cur.execute("SELECT review_label, COUNT(*)::int FROM public.runtime_anomalies GROUP BY review_label")
                review_dist = {str(r[0]): int(r[1]) for r in cur.fetchall()}
                cur.execute(
                    """
                    SELECT CASE
                               WHEN detector_name LIKE 'P1_4_%%' THEN 'P1_4_STATIC'
                               WHEN detector_name LIKE 'ML_%%' THEN 'ML_ENGINE_FULL'
                               ELSE detector_name
                           END AS fam,
                           COUNT(*) FILTER (WHERE review_label = 'CONFIRMED')::int AS tp,
                           COUNT(*) FILTER (WHERE review_label = 'FALSE_POSITIVE')::int AS fp,
                           COUNT(*) FILTER (WHERE review_label IN ('CONFIRMED', 'FALSE_POSITIVE'))::int AS reviewed
                    FROM public.runtime_anomalies
                    GROUP BY 1
                    """
                )
                live_by_fam = {
                    str(r[0]): {
                        "confirmed_tp": int(r[1]),
                        "false_positive_fp": int(r[2]),
                        "reviewed": int(r[3]),
                        "live_precision": round(int(r[1]) / int(r[3]), 4) if int(r[3]) > 0 else None,
                    }
                    for r in cur.fetchall()
                }

        total_inc = sum(review_dist.values())
        uncertain_cnt = review_dist.get("UNREVIEWED", 0) + review_dist.get("INCONCLUSIVE", 0)
        confirmed_tot = review_dist.get("CONFIRMED", 0)
        fp_tot = review_dist.get("FALSE_POSITIVE", 0)
        reviewed_tot = confirmed_tot + fp_tot

        p14_vol = sum(cnt for name, cnt in det_counts.items() if name.startswith("P1_4_"))
        ml_vol = sum(cnt for name, cnt in det_counts.items() if name.startswith("ML_"))
        ad2_vol = int(early_ov["summary"]["ad2_dynamic"]["total"])
        hst_vol = int(early_ov["summary"]["hst_shadow"]["total"])
        early_vol = int(early_ov["summary"]["early_1m"]["total"]) + int(early_ov["summary"]["early_5m"]["total"])
        gov = self.adaptation_governance()
        drifted_slots = sum(1 for d in gov["slot_decisions"] if d["has_drift"])
        comp_paths = comp.get("comparison", {}).get("paths", {})
        ad3_static = ad3_mat.get("comparison", {}).get("static", {})
        ad3_dyn = ad3_mat.get("comparison", {}).get("dynamic", {})
        ad5_hold = ad5_slot.get("holdout_evaluation", {}).get("candidate", {})

        return {
            "detectors": [
                {"name": "P1_4_STATIC", "role": "OFFICIAL_BASELINE", "mode": "OFFICIAL_ACTIVE", "status": "ACTIVE", "detection_volume": p14_vol, "live_reviewed": live_by_fam.get("P1_4_STATIC"), "label_source": "OFFLINE: SYNTHETIC_SCENARIO_MATRIX · LIVE: NOC reviews", "metrics": {k: ad3_static.get(k) for k in ("precision", "recall", "f1", "tp", "fp", "fn", "tn", "coverage")}},
                {"name": "EARLY_1M_5M_SHADOW", "role": "EARLY_STREAMING_SHADOW", "mode": "SHADOW_ONLY", "status": "ACTIVE_SHADOW", "detection_volume": early_vol, "live_reviewed": None, "label_source": "LIVE_EVENT_TIME (1m/5m/15m Bytewax contract -> 008 tables)", "metrics": None},
                {"name": "AD2_DYNAMIC", "role": "SHADOW_ADAPTIVE", "mode": "SHADOW_ONLY", "status": "ACTIVE_SHADOW", "detection_volume": ad2_vol, "live_reviewed": None, "label_source": "LIVE_SHADOW (008 alerts) · OFFLINE: SYNTHETIC_SCENARIO_MATRIX", "metrics": {k: ad3_dyn.get(k) for k in ("precision", "recall", "f1", "tp", "fp", "fn", "tn", "coverage")}},
                {"name": "ML_IF_ONLY", "role": "SHADOW_ML", "mode": "SHADOW_ONLY", "status": "READY" if self._ml_engine.is_ready else "ARTIFACT_MISSING", "detection_volume": ml_vol, "live_reviewed": live_by_fam.get("ML_ENGINE_FULL"), "label_source": "OFFLINE: PROTOCOL_FIXTURE_ONLY (not prod accuracy)", "metrics": comp_paths.get("ml_if_only")},
                {"name": "ML_ENGINE_FULL", "role": "SHADOW_ML", "mode": "SHADOW_ONLY", "status": "READY" if self._ml_engine.is_ready else "ARTIFACT_MISSING", "detection_volume": ml_vol, "live_reviewed": live_by_fam.get("ML_ENGINE_FULL"), "label_source": "OFFLINE: PROTOCOL_FIXTURE_ONLY · LIVE: runtime_anomalies", "metrics": comp_paths.get("ml_engine_full")},
                {"name": "HST_RUNTIME_SHADOW", "role": "SHADOW_STREAMING_ML", "mode": "SHADOW_ONLY", "status": "ACTIVE_SHADOW", "detection_volume": hst_vol, "live_reviewed": None, "label_source": "LIVE_PREQUENTIAL_SHADOW (score-then-update -> 008 alerts)", "metrics": comp_paths.get("hst")},
                {"name": "ADWIN_DRIFT", "role": "CONCEPT_DRIFT", "mode": "SHADOW_ONLY", "status": "ACTIVE_SHADOW", "detection_volume": drifted_slots, "live_reviewed": None, "label_source": "LIVE_TIME_SLOT_DRIFT (persisted in adwin_signal_checkpoint)", "metrics": None},
                {"name": "LEARNING_CONTROLLER", "role": "ADAPTATION_ORCHESTRATOR", "mode": "SHADOW_ONLY", "status": "ACTIVE_SHADOW", "detection_volume": 1 if gov["shadow_candidate"] else 0, "live_reviewed": None, "label_source": "CONTROLLED_HOLDOUT_SIMULATION (ad5.time_slot_adaptation.v1)", "metrics": {k: ad5_hold.get(k) for k in ("precision", "recall", "f1", "tp", "fp", "fn", "tn")} if ad5_hold else None},
            ],
            "live_review_summary": {
                "total_incidents": total_inc,
                "reviewed_total": reviewed_tot,
                "confirmed_tp": confirmed_tot,
                "false_positive_fp": fp_tot,
                "live_precision": round(confirmed_tot / reviewed_tot, 4) if reviewed_tot > 0 else None,
                "fp_rate": round(fp_tot / reviewed_tot, 4) if reviewed_tot > 0 else None,
            },
            "early_shadow": early_ov,
            "uncertain_label_ratio": round(uncertain_cnt / total_inc, 4) if total_inc else 0.0,
            "review_distribution": review_dist,
            "ground_truth_status": "PARTIAL_NOC_REVIEWS_ONLY" if reviewed_tot > 0 else "NO_TRUSTED_PRODUCTION_LABELS_YET",
            "evaluation_artifacts": {
                "ad5_time_slot_holdout": ad5_slot.get("holdout_evaluation"),
                "ad3_scenario_matrix": ad3_mat.get("comparison"),
                "ml_artifact": comp.get("isolation_forest_artifact"),
            },
            "governance": gov,
        }

    def data_quality_report(self) -> dict[str, Any]:
        redis_probe = probe_redis_telemetry()
        with self._connect() as conn:
            with conn.cursor() as cur:
                has_camp = self._check_campaign_col(cur)
                camp_expr = "COUNT(*) FILTER (WHERE campaign_id IS NULL)::int" if has_camp else "COUNT(*)::int"
                cur.execute(
                    f"""
                    SELECT COUNT(*)::int,
                           COUNT(*) FILTER (WHERE duration IS NULL)::int,
                           COUNT(*) FILTER (WHERE duration < 0)::int,
                           COUNT(*) FILTER (WHERE duration = 0)::int,
                           COUNT(*) FILTER (WHERE carrier IS NULL OR trim(carrier) = '')::int,
                           {camp_expr},
                           COUNT(*) FILTER (WHERE start_time > now())::int,
                           MAX(start_time)
                    FROM public.calls_stream
                    """
                )
                raw_total, miss_dur, inv_dur, zero_dur, null_car, null_camp, future_cnt, latest_evt = cur.fetchone()
                cur.execute("SELECT COUNT(*) FILTER (WHERE is_imputed)::int, COUNT(*)::int, MAX(bucket_time) FROM public.call_timeseries")
                imputed, total_b, latest_agg = cur.fetchone()
                cur.execute(
                    """
                    SELECT COUNT(*) FILTER (WHERE status = 'COMPLETED')::int,
                           COUNT(*) FILTER (WHERE status = 'PENDING')::int,
                           COUNT(*) FILTER (WHERE status = 'FAILED')::int
                    FROM public.aggregate_rebuild_queue
                    """
                )
                rq_done, rq_pend, rq_fail = cur.fetchone()
        reconcile = self.reconcile_raw_vs_aggregate()
        dlq_len = int(redis_probe.get("dlq_len", 0)) if redis_probe.get("up") else 0
        latest_evt_iso = _fmt_utc(latest_evt) if latest_evt else None
        latest_agg_iso = _fmt_utc(latest_agg) if latest_agg else None
        freshness_s = round(max(0.0, (datetime.now(timezone.utc) - _parse_iso(latest_evt_iso)).total_seconds()), 1) if latest_evt_iso else None
        return {
            "raw_records": int(raw_total),
            "event_records": int(raw_total),
            "missing_records": int(miss_dur) + int(null_car),
            "invalid_duration_records": int(inv_dur),
            "zero_duration_records": int(zero_dur),
            "null_campaign_records": int(null_camp),
            "duplicate_records_blocked": self._duplicate_guard_count,
            "conflict_records_rejected": dlq_len + self._conflict_guard_count,
            "dlq_quarantined_records": dlq_len,
            "rebuild_queue": {"completed": int(rq_done), "pending": int(rq_pend), "failed": int(rq_fail)},
            "late_or_future_events": int(future_cnt),
            "imputed_buckets": int(imputed),
            "total_buckets": int(total_b),
            "provenance_coverage_pct": round(100.0 * (raw_total - null_car) / raw_total, 2) if raw_total else 0.0,
            "reconciliation": reconcile,
            "latest_event_time": latest_evt_iso,
            "latest_aggregate_time": latest_agg_iso,
            "freshness_lag_seconds": freshness_s,
        }

    def system_health_matrix(self) -> dict[str, Any]:
        tel = collect_host_telemetry()
        redis_probe = probe_redis_telemetry()
        t0 = time.perf_counter()
        pg_ok, pg_ms, pg_ver, pg_conns, rebuild_pending, rebuild_failed = False, None, "unknown", 0, 0, 0
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT current_setting('server_version'), (SELECT COUNT(*) FROM pg_stat_activity WHERE datname = current_database())")
                    pg_ver, pg_conns = cur.fetchone()
                    cur.execute(
                        "SELECT COUNT(*) FILTER (WHERE status = 'PENDING'), COUNT(*) FILTER (WHERE status = 'FAILED') FROM public.aggregate_rebuild_queue"
                    )
                    rebuild_pending, rebuild_failed = cur.fetchone()
                    pg_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    pg_ok = True
        except Exception:
            pass
        h = self.health()
        uptime_s = round((datetime.now(timezone.utc) - self._started_at).total_seconds(), 1)
        now_iso = _fmt_utc(datetime.now(timezone.utc))

        return {
            "overall": "HEALTHY" if pg_ok and redis_probe["up"] else ("HEALTHY_PG_NO_REDIS" if pg_ok else "DEGRADED"),
            "local_mode_active": False,
            "services": [
                {
                    "name": "PostgreSQL (Official Canonical)",
                    "status": "HEALTHY" if pg_ok else "DOWN",
                    "endpoint": f"{self.db_config['host']}:{self.db_config['port']}/{self.db_config['dbname']}",
                    "latency_ms": pg_ms,
                    "throughput": f"{h['counts']['calls_stream']:,} CDRs · {pg_conns} active conns",
                    "cpu": tel["cpu"],
                    "memory": tel["memory"],
                    "last_heartbeat": now_iso if pg_ok else None,
                    "detail": f"PostgreSQL {pg_ver} · Direct canonical connection",
                },
                {
                    "name": "FastAPI Backend",
                    "status": "HEALTHY",
                    "endpoint": "127.0.0.1:8001",
                    "latency_ms": 1.0,
                    "throughput": f"Uptime {uptime_s}s · {h['counts']['call_timeseries']} buckets",
                    "cpu": tel["cpu"],
                    "memory": tel["memory"],
                    "last_heartbeat": now_iso,
                    "detail": f"Running on {h['os']} with PostgresRuntimeAdapter",
                },
                {
                    "name": "Detector Worker (P1.4 + ML + AD-5)",
                    "status": "HEALTHY",
                    "endpoint": "PostgreSQL -> runtime_anomalies",
                    "latency_ms": None,
                    "throughput": f"{h['counts']['detection_incidents']} incidents · baseline {h['active_baseline_version']}",
                    "cpu": tel["cpu"],
                    "memory": tel["memory"],
                    "last_heartbeat": now_iso,
                    "detail": f"ML Engine ready={h['ml_inference_ready']} · ADWIN/HST shadow-only · rebuild_queue(pending={rebuild_pending}, failed={rebuild_failed})",
                },
                {
                    "name": "Redis Stream (scc_call_stream)",
                    "status": "HEALTHY" if redis_probe["up"] else "NOT_CONNECTED",
                    "endpoint": redis_probe["endpoint"],
                    "latency_ms": redis_probe["latency_ms"],
                    "throughput": f"{redis_probe.get('xlen', 0)} stream entries" if redis_probe["up"] else "Not running locally",
                    "cpu": "NO_TELEMETRY",
                    "memory": "NO_TELEMETRY",
                    "last_heartbeat": now_iso if redis_probe["up"] else None,
                    "detail": redis_probe["detail"],
                },
                {
                    "name": "Frontend (React + Vite)",
                    "status": "HEALTHY",
                    "endpoint": "localhost:5173",
                    "latency_ms": None,
                    "throughput": "Enterprise Observability SPA",
                    "cpu": "NO_TELEMETRY",
                    "memory": "NO_TELEMETRY",
                    "last_heartbeat": now_iso,
                    "detail": "Connected via Vite /api proxy",
                },
                {
                    "name": "SCC Producer",
                    "status": "ON_DEMAND",
                    "endpoint": "producer.py / POST /api/v1/pipeline/simulate",
                    "latency_ms": None,
                    "throughput": "Direct DBWriter + Redis Stream",
                    "cpu": "NO_TELEMETRY",
                    "memory": "NO_TELEMETRY",
                    "last_heartbeat": None,
                    "detail": "Run producer.py or trigger controlled batch via API",
                },
            ],
            "reconciliation": h["reconciliation"],
        }

    # ------------------------------------------------------------------
    # Live Controlled Batch Simulation directly into PostgreSQL
    # ------------------------------------------------------------------
    def generate_bucket_cdrs(
        self,
        *,
        bucket_start: datetime,
        scenario: str = "normal",
        outage_carrier: str = "VIETTEL",
        campaign_id: int | None = None,
    ) -> list[dict[str, Any]]:
        import random
        rng = random.Random()
        b_start = _floor_15m(_parse_iso(bucket_start))
        hour = b_start.hour
        base_mu = DEFAULT_HOUR_PROFILES.get(str(hour), {"mean": 180.0})["mean"]
        if scenario == "traffic_drop":
            n_calls = rng.randint(2, 10)
        elif scenario == "campaign_shift_h14":
            n_calls = max(100, int(rng.gauss(380.0, 16.0)))
        else:
            n_calls = max(50, int(rng.gauss(base_mu, 16.0)))
        target_camp = int(campaign_id) if campaign_id is not None else 1
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COALESCE(MAX(call_id), 100000) + 1 FROM public.calls_stream")
                call_id = int(cur.fetchone()[0])
                cur.execute("SELECT customer_id FROM public.campaign_targets WHERE campaign_id = %s", (target_camp,))
                camp_custs = [int(r[0]) for r in cur.fetchall()]
                if not camp_custs:
                    cur.execute("SELECT customer_id FROM public.customers ORDER BY customer_id LIMIT 200")
                    camp_custs = [int(r[0]) for r in cur.fetchall()] or [1]

        carriers = ("VIETTEL", "VNPT", "MOBIFONE")
        normal_res = ("ANSWERED", "NO_ANSWER", "BUSY", "CALLBACK_REQUESTED", "VOICEMAIL")
        tech_errs = tuple(sorted(TECHNICAL_FAILURE_RESULTS))
        records = []
        for off in sorted(rng.randint(1, 880) for _ in range(n_calls)):
            c_start = b_start + timedelta(seconds=off)
            if scenario == "sip_503_outage" and rng.random() < 0.38:
                carrier, res, dur = outage_carrier, "503_CONGESTION", rng.randint(1, 3)
            elif scenario == "stuck_bot":
                carrier = rng.choice(carriers)
                res = rng.choices(["NO_ANSWER", "BUSY", "ANSWERED"], weights=[0.55, 0.25, 0.20])[0]
                dur = rng.randint(1, 4)
            else:
                carrier = rng.choices(carriers, weights=[0.52, 0.30, 0.18])[0]
                if rng.random() < 0.017:
                    res, dur = rng.choice(tech_errs), rng.randint(1, 4)
                else:
                    res = rng.choices(normal_res, weights=[0.56, 0.22, 0.10, 0.08, 0.04])[0]
                    dur = rng.randint(35, 190) if res in CONNECTED_RESULTS else rng.randint(6, 22)
            c_end = c_start + timedelta(seconds=dur)
            records.append({
                "call_id": call_id,
                "start_time": c_start.replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S"),
                "end_time": c_end.replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S"),
                "duration": dur,
                "result_code": res,
                "carrier": carrier,
                "employee_id": rng.randint(2, 6),
                "campaign_id": target_camp,
                "customer_id": rng.choice(camp_custs),
            })
            call_id += 1
        return records

    # ------------------------------------------------------------------
    # Data Analyst Business Workbench & Campaigns CRUD (PostgreSQL)
    # ------------------------------------------------------------------
    def analytics_business_workbench(
        self,
        *,
        range_key: str = "7d",
        start: str | None = None,
        end: str | None = None,
        carrier: str | None = None,
        error_code: str | None = None,
        campaign_id: int | None = None,
    ) -> dict[str, Any]:
        start_dt, end_dt = self._range_bounds(range_key, start=start, end=end)
        clauses = ["cs.start_time >= %s", "cs.start_time < %s"]
        args: list[Any] = [start_dt, end_dt]
        if carrier and carrier != "All":
            clauses.append("cs.carrier = %s")
            args.append(carrier)
        if error_code and error_code != "All":
            clauses.append("cs.result_code = %s")
            args.append(error_code)
        if campaign_id is not None:
            clauses.append("cs.campaign_id = %s")
            args.append(int(campaign_id))
        where_sql = " AND ".join(clauses)

        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # 1. Short-call & duration percentiles
                cur.execute(
                    f"""
                    SELECT COUNT(*)::int AS total_calls,
                           COUNT(*) FILTER (WHERE cs.duration <= 10)::int AS short_calls_le_10s,
                           COALESCE(ROUND(AVG(cs.duration)::numeric, 2), 0.0) AS mean_duration_s,
                           COALESCE(ROUND((PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY cs.duration))::numeric, 1), 0.0) AS p50_duration_s,
                           COALESCE(ROUND((PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY cs.duration))::numeric, 1), 0.0) AS p90_duration_s,
                           COALESCE(ROUND((PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY cs.duration))::numeric, 1), 0.0) AS p95_duration_s
                    FROM public.calls_stream cs
                    WHERE {where_sql}
                    """,
                    args,
                )
                sc_row = cur.fetchone()
                tot_sc = int(sc_row["total_calls"] or 0)
                short_cnt = int(sc_row["short_calls_le_10s"] or 0)
                short_call_summary = {
                    "total_calls": tot_sc,
                    "short_calls_le_10s": short_cnt,
                    "short_call_ratio_pct": round(100.0 * short_cnt / tot_sc, 2) if tot_sc else 0.0,
                    "mean_duration_s": float(sc_row["mean_duration_s"] or 0.0),
                    "p50_duration_s": float(sc_row["p50_duration_s"] or 0.0),
                    "p90_duration_s": float(sc_row["p90_duration_s"] or 0.0),
                    "p95_duration_s": float(sc_row["p95_duration_s"] or 0.0),
                }

                # 2. Power BI Golden Hours Matrix (all observed hours 00..23)
                cur.execute(
                    f"""
                    SELECT EXTRACT(HOUR FROM cs.start_time)::int AS hr,
                           COUNT(*)::int AS calls_total,
                           COUNT(*) FILTER (WHERE cs.result_code = 'ANSWERED')::int AS calls_answered,
                           COUNT(*) FILTER (WHERE cs.result_code = ANY(%s))::int AS calls_connected,
                           COUNT(*) FILTER (WHERE cs.result_code = ANY(%s))::int AS technical_failures,
                           COUNT(*) FILTER (WHERE cs.duration <= 10)::int AS short_calls,
                           COALESCE(ROUND(AVG(cs.duration)::numeric, 2), 0.0) AS avg_duration_s
                    FROM public.calls_stream cs
                    WHERE {where_sql}
                    GROUP BY 1 ORDER BY 1 ASC
                    """,
                    [list(CONNECTED_RESULTS), list(TECHNICAL_FAILURE_RESULTS), *args],
                )
                gh_rows = []
                for r in cur.fetchall():
                    t = int(r["calls_total"] or 0)
                    ans = int(r["calls_answered"] or 0)
                    con = int(r["calls_connected"] or 0)
                    tf = int(r["technical_failures"] or 0)
                    sh = int(r["short_calls"] or 0)
                    avg_d = float(r["avg_duration_s"] or 0.0)
                    asr = round(100.0 * ans / t, 2) if t else 0.0
                    cr = round(100.0 * con / t, 2) if t else 0.0
                    fr = round(100.0 * tf / t, 2) if t else 0.0
                    shr = round(100.0 * sh / t, 2) if t else 0.0
                    dur_norm = min(avg_d / 120.0 * 100.0, 100.0)
                    score = round(max(0.0, 0.45 * asr + 0.30 * cr + 0.15 * dur_norm - 0.50 * fr), 1)
                    hr = int(r["hr"])
                    gh_rows.append({
                        "hour": hr,
                        "label": f"{hr:02d}:00–{(hr + 1) % 24:02d}:00",
                        "calls_total": t,
                        "calls_answered": ans,
                        "calls_connected": con,
                        "technical_failures": tf,
                        "asr_pct": asr,
                        "connection_rate_pct": cr,
                        "failure_rate_pct": fr,
                        "avg_duration_s": avg_d,
                        "short_call_ratio_pct": shr,
                        "golden_score": score,
                    })
                ranked = sorted(gh_rows, key=lambda x: (-x["golden_score"], -x["calls_total"]))
                rank_map = {item["hour"]: idx + 1 for idx, item in enumerate(ranked)}
                for item in gh_rows:
                    rk = rank_map[item["hour"]]
                    item["rank"] = rk
                    if item["failure_rate_pct"] >= 8.0 or item["golden_score"] < 30.0:
                        item["tier"] = "AVOID"
                    elif rk <= 3 and item["golden_score"] >= 45.0:
                        item["tier"] = "GOLDEN"
                    elif item["golden_score"] >= 40.0:
                        item["tier"] = "GOOD"
                    else:
                        item["tier"] = "STANDARD"

                # 3. Full Business Disposition Breakdown (joined with public.call_results)
                cur.execute(
                    f"""
                    SELECT cs.result_code,
                           COALESCE(cr.description, cs.result_code) AS description,
                           COALESCE(cr.is_system_error, cs.result_code = ANY(%s)) AS is_system_error,
                           COUNT(*)::int AS calls,
                           COALESCE(ROUND(AVG(cs.duration)::numeric, 1), 0.0) AS avg_duration_s
                    FROM public.calls_stream cs
                    LEFT JOIN public.call_results cr ON cr.result_code = cs.result_code
                    WHERE {where_sql}
                    GROUP BY 1, 2, 3
                    ORDER BY calls DESC
                    """,
                    [list(TECHNICAL_FAILURE_RESULTS), *args],
                )
                dispositions = []
                for r in cur.fetchall():
                    code = str(r["result_code"] or "UNKNOWN")
                    cnt = int(r["calls"] or 0)
                    cat = (
                        "TECHNICAL_ERROR"
                        if (bool(r["is_system_error"]) or code in TECHNICAL_FAILURE_RESULTS)
                        else ("CONNECTED" if code in CONNECTED_RESULTS else "BUSINESS_NON_CONNECT")
                    )
                    dispositions.append({
                        "result_code": code,
                        "description": str(r["description"]),
                        "category": cat,
                        "calls": cnt,
                        "share_pct": round(100.0 * cnt / tot_sc, 2) if tot_sc else 0.0,
                        "avg_duration_s": float(r["avg_duration_s"] or 0.0),
                    })

                # 4. Multi-Carrier Time-Series Trend (hourly buckets for crisp overlay)
                cur.execute(
                    f"""
                    SELECT date_trunc('hour', cs.start_time) AS bucket_time,
                           COALESCE(NULLIF(trim(cs.carrier), ''), 'UNKNOWN') AS carrier,
                           COUNT(*)::int AS calls_total,
                           COUNT(*) FILTER (WHERE cs.result_code = 'ANSWERED')::int AS calls_answered,
                           COUNT(*) FILTER (WHERE cs.result_code = ANY(%s))::int AS technical_failures
                    FROM public.calls_stream cs
                    WHERE {where_sql}
                    GROUP BY 1, 2
                    ORDER BY 1 ASC, 2 ASC
                    """,
                    [list(TECHNICAL_FAILURE_RESULTS), *args],
                )
                ct_map: dict[str, dict[str, Any]] = {}
                carriers_seen: set[str] = set()
                for r in cur.fetchall():
                    bt = _fmt_utc(r["bucket_time"])
                    car = str(r["carrier"])
                    carriers_seen.add(car)
                    t = int(r["calls_total"] or 0)
                    ans = int(r["calls_answered"] or 0)
                    tf = int(r["technical_failures"] or 0)
                    ct_map.setdefault(bt, {"bucket_time": bt, "carriers": {}})["carriers"][car] = {
                        "calls_total": t,
                        "asr_pct": round(100.0 * ans / t, 2) if t else 0.0,
                        "failure_rate_pct": round(100.0 * tf / t, 2) if t else 0.0,
                    }
                carrier_trend = {
                    "carriers": sorted(carriers_seen),
                    "points": [ct_map[k] for k in sorted(ct_map)],
                }

                # 5. Employee / Agent Productivity (joined with public.employees)
                cur.execute(
                    f"""
                    SELECT e.employee_id, e.employee_code, e.full_name, e.position, e.status,
                           COUNT(cs.call_id)::int AS calls_total,
                           COUNT(cs.call_id) FILTER (WHERE cs.result_code = 'ANSWERED')::int AS calls_answered,
                           COUNT(cs.call_id) FILTER (WHERE cs.result_code = ANY(%s))::int AS calls_connected,
                           COUNT(cs.call_id) FILTER (WHERE cs.result_code = ANY(%s))::int AS technical_failures,
                           COUNT(cs.call_id) FILTER (WHERE cs.duration <= 10)::int AS short_calls,
                           COALESCE(ROUND(AVG(cs.duration)::numeric, 1), 0.0) AS avg_duration_s
                    FROM public.employees e
                    LEFT JOIN public.calls_stream cs
                      ON cs.employee_id = e.employee_id AND {where_sql}
                    GROUP BY e.employee_id, e.employee_code, e.full_name, e.position, e.status
                    ORDER BY calls_total DESC, e.employee_id ASC
                    """,
                    [list(CONNECTED_RESULTS), list(TECHNICAL_FAILURE_RESULTS), *args],
                )
                employees_perf = []
                for r in cur.fetchall():
                    t = int(r["calls_total"] or 0)
                    ans = int(r["calls_answered"] or 0)
                    con = int(r["calls_connected"] or 0)
                    tf = int(r["technical_failures"] or 0)
                    sh = int(r["short_calls"] or 0)
                    employees_perf.append({
                        "employee_id": int(r["employee_id"]),
                        "employee_code": str(r["employee_code"]),
                        "full_name": str(r["full_name"]),
                        "position": str(r["position"]),
                        "status": str(r["status"]),
                        "calls_total": t,
                        "calls_answered": ans,
                        "asr_pct": round(100.0 * ans / t, 2) if t else 0.0,
                        "connection_rate_pct": round(100.0 * con / t, 2) if t else 0.0,
                        "technical_failures": tf,
                        "failure_rate_pct": round(100.0 * tf / t, 2) if t else 0.0,
                        "short_call_ratio_pct": round(100.0 * sh / t, 2) if t else 0.0,
                        "avg_duration_s": float(r["avg_duration_s"] or 0.0),
                    })

                # 6. Campaign Rollup for Analytics filter & comparison
                cur.execute(
                    f"""
                    SELECT c.campaign_id, c.campaign_name, c.status,
                           COUNT(cs.call_id)::int AS calls_total,
                           COUNT(cs.call_id) FILTER (WHERE cs.result_code = 'ANSWERED')::int AS calls_answered,
                           COUNT(cs.call_id) FILTER (WHERE cs.result_code = ANY(%s))::int AS calls_connected,
                           COUNT(cs.call_id) FILTER (WHERE cs.result_code = ANY(%s))::int AS technical_failures,
                           COALESCE(ROUND(AVG(cs.duration)::numeric, 1), 0.0) AS avg_duration_s
                    FROM public.campaigns c
                    LEFT JOIN public.calls_stream cs
                      ON cs.campaign_id = c.campaign_id AND {where_sql}
                    GROUP BY c.campaign_id, c.campaign_name, c.status
                    ORDER BY calls_total DESC, c.campaign_id ASC
                    """,
                    [list(CONNECTED_RESULTS), list(TECHNICAL_FAILURE_RESULTS), *args],
                )
                camp_rollup = []
                for r in cur.fetchall():
                    t = int(r["calls_total"] or 0)
                    ans = int(r["calls_answered"] or 0)
                    con = int(r["calls_connected"] or 0)
                    tf = int(r["technical_failures"] or 0)
                    camp_rollup.append({
                        "campaign_id": int(r["campaign_id"]),
                        "campaign_name": str(r["campaign_name"]),
                        "status": str(r["status"]),
                        "calls_total": t,
                        "asr_pct": round(100.0 * ans / t, 2) if t else 0.0,
                        "connection_rate_pct": round(100.0 * con / t, 2) if t else 0.0,
                        "failure_rate_pct": round(100.0 * tf / t, 2) if t else 0.0,
                        "avg_duration_s": float(r["avg_duration_s"] or 0.0),
                    })

        return {
            "range": {"start": _fmt_utc(start_dt), "end": _fmt_utc(end_dt)},
            "short_call_summary": short_call_summary,
            "golden_hours_matrix": gh_rows,
            "disposition_breakdown": dispositions,
            "carrier_trend": carrier_trend,
            "employee_performance": employees_perf,
            "campaign_rollup": camp_rollup,
        }

    def list_campaigns(self, *, status: str | None = None) -> dict[str, Any]:
        clauses = []
        args: list[Any] = []
        if status and status != "All":
            clauses.append("c.status = %s")
            args.append(status)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    f"""
                    WITH target_stats AS (
                        SELECT campaign_id,
                               COUNT(*)::int AS targets_total,
                               COUNT(*) FILTER (WHERE status = 'queued')::int AS targets_queued,
                               COUNT(*) FILTER (WHERE status = 'in_progress')::int AS targets_in_progress,
                               COUNT(*) FILTER (WHERE status = 'done')::int AS targets_done,
                               COUNT(*) FILTER (WHERE status IN ('failed', 'declined'))::int AS targets_failed
                        FROM public.campaign_targets
                        GROUP BY campaign_id
                    ),
                    call_stats AS (
                        SELECT campaign_id,
                               COUNT(*)::int AS calls_total,
                               COUNT(*) FILTER (WHERE result_code = 'ANSWERED')::int AS calls_answered,
                               COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS calls_connected,
                               COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS technical_failures,
                               COUNT(*) FILTER (WHERE result_code = ANY(%s))::int AS business_failures,
                               COALESCE(ROUND(AVG(duration)::numeric, 1), 0.0) AS avg_duration_s,
                               COUNT(DISTINCT employee_id) FILTER (WHERE employee_id IS NOT NULL)::int AS active_agents,
                               MAX(start_time) AS latest_call_time
                        FROM public.calls_stream
                        WHERE campaign_id IS NOT NULL
                        GROUP BY campaign_id
                    )
                    SELECT c.campaign_id, c.campaign_name, c.description, c.start_date, c.end_date,
                           c.status, c.manager_id, c.created_by, c.created_at,
                           m.full_name AS manager_name, m.employee_code AS manager_code,
                           cb.full_name AS created_by_name,
                           COALESCE(ts.targets_total, 0) AS targets_total,
                           COALESCE(ts.targets_queued, 0) AS targets_queued,
                           COALESCE(ts.targets_in_progress, 0) AS targets_in_progress,
                           COALESCE(ts.targets_done, 0) AS targets_done,
                           COALESCE(ts.targets_failed, 0) AS targets_failed,
                           COALESCE(cs.calls_total, 0) AS calls_total,
                           COALESCE(cs.calls_answered, 0) AS calls_answered,
                           COALESCE(cs.calls_connected, 0) AS calls_connected,
                           COALESCE(cs.technical_failures, 0) AS technical_failures,
                           COALESCE(cs.business_failures, 0) AS business_failures,
                           COALESCE(cs.avg_duration_s, 0.0) AS avg_duration_s,
                           COALESCE(cs.active_agents, 0) AS active_agents,
                           cs.latest_call_time
                    FROM public.campaigns c
                    LEFT JOIN public.employees m ON m.employee_id = c.manager_id
                    LEFT JOIN public.employees cb ON cb.employee_id = c.created_by
                    LEFT JOIN target_stats ts ON ts.campaign_id = c.campaign_id
                    LEFT JOIN call_stats cs ON cs.campaign_id = c.campaign_id
                    {where_sql}
                    ORDER BY c.campaign_id DESC
                    """,
                    [list(CONNECTED_RESULTS), list(TECHNICAL_FAILURE_RESULTS), list(BUSINESS_FAILURE_RESULTS), *args],
                )
                campaigns = []
                for r in cur.fetchall():
                    item = _clean_row(r)
                    t = int(item["calls_total"] or 0)
                    item["asr_pct"] = round(100.0 * int(item["calls_answered"] or 0) / t, 2) if t else 0.0
                    item["connection_rate_pct"] = round(100.0 * int(item["calls_connected"] or 0) / t, 2) if t else 0.0
                    item["failure_rate_pct"] = round(100.0 * int(item["technical_failures"] or 0) / t, 2) if t else 0.0
                    tgt = int(item["targets_total"] or 0)
                    item["target_completion_pct"] = round(100.0 * int(item["targets_done"] or 0) / tgt, 1) if tgt else 0.0
                    campaigns.append(item)

                cur.execute(
                    "SELECT employee_id, employee_code, full_name, position, status FROM public.employees ORDER BY employee_id ASC"
                )
                employees = [_clean_row(r) for r in cur.fetchall()]
                cur.execute("SELECT COUNT(*)::int AS cnt FROM public.customers")
                customers_total = int(cur.fetchone()["cnt"])
                cur.execute("SELECT result_id, result_code, description, is_system_error FROM public.call_results ORDER BY result_id ASC")
                call_results = [_clean_row(r) for r in cur.fetchall()]

        return {
            "campaigns": campaigns,
            "employees": employees,
            "customers_total": customers_total,
            "call_results": call_results,
        }

    def create_campaign(
        self,
        *,
        campaign_name: str,
        description: str = "",
        start_date: str,
        end_date: str | None = None,
        status: str = "draft",
        manager_id: int = 1,
        created_by: int = 1,
    ) -> dict[str, Any]:
        if status not in {"draft", "running", "paused", "completed", "canceled"}:
            raise ValueError(f"Unsupported campaign status: {status}")
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT 1 FROM public.employees WHERE employee_id = %s", (manager_id,))
                if not cur.fetchone():
                    raise ValueError(f"manager_id={manager_id} does not exist in public.employees")
                cur.execute("SELECT 1 FROM public.employees WHERE employee_id = %s", (created_by,))
                if not cur.fetchone():
                    raise ValueError(f"created_by={created_by} does not exist in public.employees")
                cur.execute(
                    """
                    INSERT INTO public.campaigns
                        (campaign_name, description, start_date, end_date, status, manager_id, created_by)
                    VALUES (%s, %s, %s::date, %s::date, %s, %s, %s)
                    RETURNING *
                    """,
                    (
                        campaign_name.strip(),
                        description.strip() or None,
                        start_date,
                        end_date or None,
                        status,
                        int(manager_id),
                        int(created_by),
                    ),
                )
                created = _clean_row(cur.fetchone())
            conn.commit()
        return created

    def update_campaign(
        self,
        campaign_id: int,
        *,
        campaign_name: str | None = None,
        description: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        status: str | None = None,
        manager_id: int | None = None,
    ) -> dict[str, Any]:
        updates, args = [], []
        if campaign_name is not None:
            updates.append("campaign_name = %s")
            args.append(campaign_name.strip())
        if description is not None:
            updates.append("description = %s")
            args.append(description.strip() or None)
        if start_date is not None:
            updates.append("start_date = %s::date")
            args.append(start_date)
        if end_date is not None:
            updates.append("end_date = %s::date")
            args.append(end_date or None)
        if status is not None:
            if status not in {"draft", "running", "paused", "completed", "canceled"}:
                raise ValueError(f"Unsupported campaign status: {status}")
            updates.append("status = %s")
            args.append(status)
        if manager_id is not None:
            updates.append("manager_id = %s")
            args.append(int(manager_id))
        if not updates:
            raise ValueError("No fields provided to update")
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                if manager_id is not None:
                    cur.execute("SELECT 1 FROM public.employees WHERE employee_id = %s", (int(manager_id),))
                    if not cur.fetchone():
                        raise ValueError(f"manager_id={manager_id} does not exist in public.employees")
                cur.execute(
                    f"UPDATE public.campaigns SET {', '.join(updates)} WHERE campaign_id = %s RETURNING *",
                    [*args, int(campaign_id)],
                )
                row = cur.fetchone()
                if not row:
                    raise KeyError(f"campaign_id={campaign_id} not found")
                updated = _clean_row(row)
            conn.commit()
        return updated

    def campaign_detail(self, campaign_id: int) -> dict[str, Any]:
        listing = self.list_campaigns()
        camp = next((c for c in listing["campaigns"] if int(c["campaign_id"]) == int(campaign_id)), None)
        if camp is None:
            raise KeyError(f"campaign_id={campaign_id} not found")

        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # 1. Time-series from canonical call_timeseries_campaign
                cur.execute(
                    """
                    SELECT bucket_time, calls_total, calls_answered, calls_connected,
                           technical_failures, business_failures, unknown_results,
                           avg_duration, n_employees
                    FROM public.call_timeseries_campaign
                    WHERE campaign_id = %s
                    ORDER BY bucket_time ASC
                    LIMIT 300
                    """,
                    (int(campaign_id),),
                )
                ts_rows = []
                for r in cur.fetchall():
                    t = int(r["calls_total"] or 0)
                    ts_rows.append({
                        "bucket_time": _fmt_utc(r["bucket_time"]),
                        "calls_total": t,
                        "calls_answered": int(r["calls_answered"] or 0),
                        "calls_connected": int(r["calls_connected"] or 0),
                        "technical_failures": int(r["technical_failures"] or 0),
                        "business_failures": int(r["business_failures"] or 0),
                        "asr_pct": round(100.0 * int(r["calls_answered"] or 0) / t, 2) if t else 0.0,
                        "failure_rate_pct": round(100.0 * int(r["technical_failures"] or 0) / t, 2) if t else 0.0,
                        "avg_duration": float(r["avg_duration"] or 0.0),
                        "n_employees": int(r["n_employees"] or 0),
                    })

                # 2. Dispositions for this campaign
                cur.execute(
                    """
                    SELECT cs.result_code,
                           COALESCE(cr.description, cs.result_code) AS description,
                           COALESCE(cr.is_system_error, cs.result_code = ANY(%s)) AS is_system_error,
                           COUNT(*)::int AS calls,
                           COALESCE(ROUND(AVG(cs.duration)::numeric, 1), 0.0) AS avg_duration_s
                    FROM public.calls_stream cs
                    LEFT JOIN public.call_results cr ON cr.result_code = cs.result_code
                    WHERE cs.campaign_id = %s
                    GROUP BY 1, 2, 3
                    ORDER BY calls DESC
                    """,
                    (list(TECHNICAL_FAILURE_RESULTS), int(campaign_id)),
                )
                tot_c = int(camp["calls_total"] or 0)
                dispositions = [
                    {
                        "result_code": str(r["result_code"]),
                        "description": str(r["description"]),
                        "category": "TECHNICAL_ERROR"
                        if (bool(r["is_system_error"]) or r["result_code"] in TECHNICAL_FAILURE_RESULTS)
                        else ("CONNECTED" if r["result_code"] in CONNECTED_RESULTS else "BUSINESS_NON_CONNECT"),
                        "calls": int(r["calls"]),
                        "share_pct": round(100.0 * int(r["calls"]) / tot_c, 2) if tot_c else 0.0,
                        "avg_duration_s": float(r["avg_duration_s"] or 0.0),
                    }
                    for r in cur.fetchall()
                ]

                # 3. Assigned customer targets joined with customers & calls
                cur.execute(
                    """
                    SELECT ct.customer_id, cu.full_name, cu.phone, cu.email, ct.status, ct.added_at,
                           COUNT(cl.call_id)::int AS call_attempts,
                           MAX(cl.start_time) AS last_call_time,
                           (ARRAY_AGG(cr.result_code ORDER BY cl.start_time DESC) FILTER (WHERE cr.result_code IS NOT NULL))[1] AS last_result_code
                    FROM public.campaign_targets ct
                    JOIN public.customers cu ON cu.customer_id = ct.customer_id
                    LEFT JOIN public.calls cl ON cl.campaign_id = ct.campaign_id AND cl.customer_id = ct.customer_id
                    LEFT JOIN public.call_results cr ON cr.result_id = cl.result_id
                    WHERE ct.campaign_id = %s
                    GROUP BY ct.customer_id, cu.full_name, cu.phone, cu.email, ct.status, ct.added_at
                    ORDER BY ct.added_at DESC, ct.customer_id ASC
                    LIMIT 100
                    """,
                    (int(campaign_id),),
                )
                targets = [_clean_row(r) for r in cur.fetchall()]

                # 4. Available customers not yet assigned to this campaign
                cur.execute(
                    """
                    SELECT cu.customer_id, cu.full_name, cu.phone, cu.email
                    FROM public.customers cu
                    WHERE NOT EXISTS (
                        SELECT 1 FROM public.campaign_targets ct
                        WHERE ct.campaign_id = %s AND ct.customer_id = cu.customer_id
                    )
                    ORDER BY cu.customer_id ASC
                    LIMIT 60
                    """,
                    (int(campaign_id),),
                )
                available_customers = [_clean_row(r) for r in cur.fetchall()]

                # 5. Recent linked calls (Campaign <-> Customer <-> Employee <-> Result)
                cur.execute(
                    """
                    SELECT cl.call_id, cl.start_time, cl.end_time, cl.duration, cl.carrier,
                           COALESCE(cr.result_code, 'UNKNOWN') AS result_code,
                           COALESCE(cr.is_system_error, false) AS is_system_error,
                           cl.customer_id, cu.full_name AS customer_name, cu.phone AS customer_phone,
                           cl.employee_id, e.employee_code, e.full_name AS employee_name
                    FROM public.calls cl
                    LEFT JOIN public.call_results cr ON cr.result_id = cl.result_id
                    LEFT JOIN public.customers cu ON cu.customer_id = cl.customer_id
                    LEFT JOIN public.employees e ON e.employee_id = cl.employee_id
                    WHERE cl.campaign_id = %s
                    ORDER BY cl.start_time DESC, cl.call_id DESC
                    LIMIT 50
                    """,
                    (int(campaign_id),),
                )
                recent_calls = [_clean_row(r) for r in cur.fetchall()]

        return {
            "campaign": camp,
            "timeseries": ts_rows,
            "dispositions": dispositions,
            "targets": targets,
            "available_customers": available_customers,
            "recent_calls": recent_calls,
        }

    def upsert_campaign_targets(self, campaign_id: int, *, customer_ids: Sequence[int], status: str = "queued") -> dict[str, Any]:
        if status not in {"queued", "in_progress", "done", "failed", "declined"}:
            raise ValueError(f"Unsupported target status: {status}")
        ids = sorted({int(c) for c in customer_ids})
        if not ids:
            return {"campaign_id": int(campaign_id), "assigned": 0}
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM public.campaigns WHERE campaign_id = %s", (int(campaign_id),))
                if not cur.fetchone():
                    raise KeyError(f"campaign_id={campaign_id} not found")
                execute_values(
                    cur,
                    """
                    INSERT INTO public.campaign_targets (campaign_id, customer_id, status)
                    VALUES %s
                    ON CONFLICT (campaign_id, customer_id)
                    DO UPDATE SET status = EXCLUDED.status
                    """,
                    [(int(campaign_id), cid, status) for cid in ids],
                )
            conn.commit()
        return {"campaign_id": int(campaign_id), "assigned": len(ids), "status": status}

    def update_campaign_target_status(self, campaign_id: int, customer_id: int, *, status: str) -> dict[str, Any]:
        if status not in {"queued", "in_progress", "done", "failed", "declined"}:
            raise ValueError(f"Unsupported target status: {status}")
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    UPDATE public.campaign_targets
                    SET status = %s
                    WHERE campaign_id = %s AND customer_id = %s
                    RETURNING campaign_id, customer_id, status, added_at
                    """,
                    (status, int(campaign_id), int(customer_id)),
                )
                row = cur.fetchone()
                if not row:
                    raise KeyError(f"target ({campaign_id}, {customer_id}) not found")
                res = _clean_row(row)
            conn.commit()
        return res

    def reconcile_campaign_targets(self, campaign_id: int | None = None) -> dict[str, Any]:
        """Reconcile public.campaign_targets.status from actual public.calls outcomes.

        Preserves manually 'declined' targets. Marks customers with ANSWERED or
        NOT_INTERESTED as 'done', customers with active non-connect business
        outcomes (or 1-2 SIP retries) as 'in_progress', and customers with >=3
        pure technical failures as 'failed'.
        """
        scope_clause = "WHERE ct.campaign_id = %s" if campaign_id is not None else ""
        scope_args = [int(campaign_id)] if campaign_id is not None else []
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                if campaign_id is not None:
                    cur.execute("SELECT 1 FROM public.campaigns WHERE campaign_id = %s", (int(campaign_id),))
                    if not cur.fetchone():
                        raise KeyError(f"campaign_id={campaign_id} not found")
                cur.execute(
                    f"""
                    WITH call_summary AS (
                        SELECT cl.campaign_id, cl.customer_id,
                               COUNT(*)::int AS attempts,
                               BOOL_OR(cr.result_code IN ('ANSWERED', 'NOT_INTERESTED')) AS has_done,
                               BOOL_OR(cr.result_code IN ('NO_ANSWER', 'BUSY', 'CALLBACK_REQUESTED', 'VOICEMAIL')) AS has_business,
                               COUNT(*) FILTER (WHERE cr.result_code = ANY(%s))::int AS tech_fails
                        FROM public.calls cl
                        JOIN public.call_results cr ON cr.result_id = cl.result_id
                        WHERE cl.campaign_id IS NOT NULL
                        GROUP BY cl.campaign_id, cl.customer_id
                    ),
                    computed AS (
                        SELECT ct.campaign_id, ct.customer_id, ct.status AS old_status,
                               CASE
                                   WHEN ct.status = 'declined' THEN 'declined'
                                   WHEN COALESCE(cs.attempts, 0) = 0 THEN 'queued'
                                   WHEN cs.has_done THEN 'done'
                                   WHEN cs.has_business THEN 'in_progress'
                                   WHEN cs.tech_fails >= 3 THEN 'failed'
                                   ELSE 'in_progress'
                               END AS new_status
                        FROM public.campaign_targets ct
                        LEFT JOIN call_summary cs
                          ON cs.campaign_id = ct.campaign_id AND cs.customer_id = ct.customer_id
                        {scope_clause}
                    )
                    UPDATE public.campaign_targets ct
                    SET status = c.new_status
                    FROM computed c
                    WHERE ct.campaign_id = c.campaign_id
                      AND ct.customer_id = c.customer_id
                      AND ct.status IS DISTINCT FROM c.new_status
                    RETURNING ct.campaign_id, ct.customer_id, c.old_status, ct.status AS new_status
                    """,
                    [list(TECHNICAL_FAILURE_RESULTS), *scope_args],
                )
                updated_rows = cur.fetchall()

                cur.execute(
                    f"""
                    SELECT status, COUNT(*)::int AS cnt
                    FROM public.campaign_targets ct
                    {scope_clause}
                    GROUP BY status
                    """,
                    scope_args,
                )
                dist = {str(r["status"]): int(r["cnt"]) for r in cur.fetchall()}
            conn.commit()
        return {
            "campaign_id": int(campaign_id) if campaign_id is not None else None,
            "updated": len(updated_rows),
            "distribution": {
                "done": dist.get("done", 0),
                "in_progress": dist.get("in_progress", 0),
                "queued": dist.get("queued", 0),
                "failed": dist.get("failed", 0),
                "declined": dist.get("declined", 0),
            },
        }

    def ingest_and_aggregate(self, records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Write through canonical DBWriter (PostgreSQL), rebuild affected buckets, detect, and reconcile."""
        from anomaly_detection_python.db_writer import DBWriter
        validated = [validate_cdr(r) for r in records]
        writer = DBWriter()
        saved = writer.save_calls_batch(validated)
        buckets = sorted({_floor_15m(_parse_iso(r["start_time"])).replace(tzinfo=None) for r in validated})
        writer.sync_timeseries_aggregation(buckets)
        try:
            self.reconcile_campaign_targets()
        except Exception:
            pass
        detected = self.scan_and_detect_recent_buckets(limit_buckets=max(len(buckets), 10))
        reconcile = self.reconcile_raw_vs_aggregate()
        return {
            "inserted": saved,
            "duplicates": len(validated) - saved,
            "affected_buckets": [_fmt_utc(b) for b in buckets],
            "reconciliation_mismatches": reconcile["mismatch_count"],
            "incidents_detected": detected,
        }
