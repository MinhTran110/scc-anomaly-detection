"""Small, bounded data-access helpers for the Streamlit dashboard.

The dashboard must not load the complete raw CDR history during every
Streamlit rerun.  Summary views use a bounded recent window; detailed raw
calls are loaded only for a selected investigation range.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from typing import Any

import pandas as pd


RAW_COLUMNS = [
    "call_id", "start_time", "end_time", "duration", "result_code", "carrier",
]


def dashboard_raw_days(default: int = 10) -> int:
    """Return a safe raw-data retention window for dashboard queries."""
    try:
        return max(1, min(int(os.getenv("DASHBOARD_RAW_DAYS", default)), 31))
    except (TypeError, ValueError):
        return default


def load_calls_from_db(writer: Any, start_time=None, end_time=None) -> pd.DataFrame:
    """Load only a bounded raw range from the first available database.

    ``start_time``/``end_time`` are half-open.  When omitted, the query uses
    the configured recent window rather than scanning all ``calls_stream``.
    """
    if end_time is None:
        end_time = datetime.now()
    if start_time is None:
        start_time = end_time - timedelta(days=dashboard_raw_days())

    query = """
        SELECT call_id, start_time, end_time, duration, result_code, carrier
        FROM public.calls_stream
        WHERE start_time >= %s AND start_time < %s
        ORDER BY start_time ASC
    """
    for target in writer.targets:
        conn = writer._get_target_connection(target)
        if not conn or conn.closed != 0:
            continue
        try:
            with conn.cursor() as cur:
                cur.execute(query, (start_time, end_time))
                rows = cur.fetchall()
            if rows:
                return pd.DataFrame(rows, columns=RAW_COLUMNS)
        except Exception as exc:
            logging.warning("Dashboard bounded PostgreSQL query failed: %s", exc)
    return pd.DataFrame(columns=RAW_COLUMNS)


def load_error_detail(writer: Any, start_time, end_time, carrier=None) -> pd.DataFrame:
    """Load pre-aggregated technical breakdown without reading raw CDRs."""
    clauses = ["bucket_time >= %s", "bucket_time < %s"]
    args = [start_time, end_time]
    if carrier:
        clauses.append("carrier = %s")
        args.append(carrier)
    query = f"""
        SELECT bucket_time, carrier, error_code, calls_failed
        FROM public.call_timeseries_error_detail
        WHERE {' AND '.join(clauses)}
        ORDER BY bucket_time, calls_failed DESC
    """
    for target in writer.targets:
        conn = writer._get_target_connection(target)
        if not conn or conn.closed != 0:
            continue
        try:
            with conn.cursor() as cur:
                cur.execute(query, tuple(args))
                return pd.DataFrame(
                    cur.fetchall(),
                    columns=["bucket_time", "carrier", "error_code", "calls_failed"],
                )
        except Exception as exc:
            logging.warning("Dashboard detail query failed: %s", exc)
    return pd.DataFrame(columns=["bucket_time", "carrier", "error_code", "calls_failed"])


def load_carrier_breakdown(writer: Any, start_time, end_time) -> pd.DataFrame:
    """Return technical failures at bucket + carrier grain from detail rows."""
    query = """
        SELECT bucket_time, carrier, SUM(calls_failed)::integer AS technical_failures
        FROM public.call_timeseries_error_detail
        WHERE bucket_time >= %s AND bucket_time < %s
        GROUP BY bucket_time, carrier
        ORDER BY bucket_time, technical_failures DESC, carrier
    """
    columns = ["bucket_time", "carrier", "technical_failures"]
    return _load_rollup(writer, query, (start_time, end_time), columns)


def load_carrier_observation(writer: Any, start_time, end_time) -> pd.DataFrame:
    """Load carrier totals and canonical outcomes for shadow observation."""
    query = """
        SELECT date_trunc('hour', start_time)
               + floor(extract(minute FROM start_time) / 15) * interval '15 min' AS bucket_time,
               COALESCE(NULLIF(trim(carrier), ''), 'UNKNOWN') AS carrier,
               COUNT(*)::integer AS calls_total,
               COUNT(*) FILTER (WHERE result_code = 'ANSWERED')::integer AS calls_answered,
               COUNT(*) FILTER (WHERE result_code = ANY(%s))::integer AS calls_connected,
               COUNT(*) FILTER (WHERE result_code = ANY(%s))::integer AS technical_failures,
               COUNT(*) FILTER (WHERE result_code = ANY(%s))::integer AS business_failures,
               COUNT(*) FILTER (WHERE result_code IS NOT NULL AND result_code <> ALL(%s))::integer AS unknown_results,
               ROUND(AVG(duration)::numeric, 2) AS avg_duration,
               COUNT(DISTINCT employee_id) FILTER (WHERE employee_id IS NOT NULL)::integer AS n_employees
        FROM public.calls_stream
        WHERE start_time >= %s AND start_time < %s
        GROUP BY 1, 2
        ORDER BY 1, 2
    """
    from result_mapping import BUSINESS_FAILURE_RESULTS, CONNECTED_RESULTS, KNOWN_RESULT_CODES, TECHNICAL_FAILURE_RESULTS
    columns = ["bucket_time", "carrier", "calls_total", "calls_answered", "calls_connected",
               "technical_failures", "business_failures", "unknown_results", "avg_duration", "n_employees"]
    return _load_rollup(
        writer,
        query,
        (list(CONNECTED_RESULTS), list(TECHNICAL_FAILURE_RESULTS), list(BUSINESS_FAILURE_RESULTS),
         list(KNOWN_RESULT_CODES), start_time, end_time),
        columns,
    )


def load_error_breakdown(writer: Any, start_time, end_time) -> pd.DataFrame:
    """Return technical failures at bucket + error-code grain from detail rows."""
    query = """
        SELECT bucket_time, error_code, SUM(calls_failed)::integer AS technical_failures
        FROM public.call_timeseries_error_detail
        WHERE bucket_time >= %s AND bucket_time < %s
        GROUP BY bucket_time, error_code
        ORDER BY bucket_time, technical_failures DESC, error_code
    """
    columns = ["bucket_time", "error_code", "technical_failures"]
    return _load_rollup(writer, query, (start_time, end_time), columns)


def load_campaign_breakdown(writer: Any, start_time, end_time) -> pd.DataFrame:
    """Load campaign aggregate; ID 0 represents legacy/unassigned CDRs."""
    query = """
        SELECT bucket_time, campaign_id, calls_total, calls_answered,
               calls_connected, technical_failures, business_failures,
               unknown_results, avg_duration, n_employees
        FROM public.call_timeseries_campaign
        WHERE bucket_time >= %s AND bucket_time < %s
        ORDER BY bucket_time, campaign_id
    """
    columns = ["bucket_time", "campaign_id", "calls_total", "calls_answered",
               "calls_connected", "technical_failures", "business_failures",
               "unknown_results", "avg_duration", "n_employees"]
    return _load_rollup(writer, query, (start_time, end_time), columns)


def _load_rollup(writer: Any, query: str, args: tuple, columns: list[str]) -> pd.DataFrame:
    for target in writer.targets:
        conn = writer._get_target_connection(target)
        if not conn or conn.closed != 0:
            continue
        try:
            with conn.cursor() as cur:
                cur.execute(query, args)
                return pd.DataFrame(cur.fetchall(), columns=columns)
        except Exception as exc:
            logging.warning("Dashboard aggregate rollup query failed: %s", exc)
    return pd.DataFrame(columns=columns)
