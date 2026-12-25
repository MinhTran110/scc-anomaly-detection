"""Shared read-only dashboard query definitions.

This module is deliberately independent of Streamlit and React. It defines
the canonical PostgreSQL read semantics that a future Streamlit migration and
the current HTTP adapter can share. It performs no writes or schema changes.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

TECHNICAL_FAILURE_RESULTS = (
    "503_CONGESTION",
    "500_SERVER_ERROR",
    "504_GATEWAY_TIMEOUT",
    "429_TOO_MANY_REQUESTS",
    "408_REQUEST_TIMEOUT",
)


def range_args(start: str | None = None, end: str | None = None) -> tuple[str, str]:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return start or (now - timedelta(hours=24)).isoformat(), end or now.isoformat()


def normalize(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def rows_as_dict(cursor) -> list[dict[str, Any]]:
    columns = [item.name for item in cursor.description]
    return [{key: normalize(value) for key, value in zip(columns, row)} for row in cursor.fetchall()]


def summary_query() -> tuple[str, tuple[Any, ...]]:
    return (
        """SELECT COUNT(*)::integer AS calls_total,
                  COUNT(*) FILTER (WHERE result_code = ANY(%s))::integer AS technical_failures,
                  ROUND(AVG(duration)::numeric, 2) AS avg_duration,
                  MAX(start_time) AS latest_event_time
           FROM public.calls_stream WHERE start_time >= %s AND start_time < %s""",
        (list(TECHNICAL_FAILURE_RESULTS),),
    )


def timeseries_sql(start: str, end: str) -> tuple[str, tuple[Any, ...]]:
    return (
        """SELECT bucket_time, calls_total, calls_connected, calls_failed,
                  avg_duration, is_imputed
           FROM public.call_timeseries
           WHERE bucket_time >= %s AND bucket_time < %s
           ORDER BY bucket_time""",
        (start, end),
    )


def carrier_sql(start: str, end: str, carrier: str | None = None) -> tuple[str, tuple[Any, ...]]:
    clause = "" if not carrier or carrier == "All" else " AND carrier = %s"
    args: list[Any] = [list(TECHNICAL_FAILURE_RESULTS), list(TECHNICAL_FAILURE_RESULTS), start, end]
    if clause:
        args.append(carrier)
    return (
        f"""SELECT COALESCE(NULLIF(trim(carrier), ''), 'UNKNOWN') AS carrier,
                  COUNT(*)::integer AS calls_total,
                  COUNT(*) FILTER (WHERE result_code = ANY(%s))::integer AS technical_failures,
                  ROUND((COUNT(*) FILTER (WHERE result_code = ANY(%s))::numeric /
                         NULLIF(COUNT(*), 0) * 100), 2) AS failure_rate
           FROM public.calls_stream
           WHERE start_time >= %s AND start_time < %s {clause}
           GROUP BY 1 ORDER BY calls_total DESC""",
        tuple(args),
    )


def error_sql(start: str, end: str, carrier: str | None = None, error_code: str | None = None):
    clauses = ["bucket_time >= %s", "bucket_time < %s"]
    args: list[Any] = [start, end]
    if carrier and carrier != "All":
        clauses.append("carrier = %s")
        args.append(carrier)
    if error_code and error_code != "All":
        clauses.append("error_code = %s")
        args.append(error_code)
    return (
        f"""SELECT error_code, carrier, SUM(calls_failed)::integer AS calls_failed
           FROM public.call_timeseries_error_detail
           WHERE {' AND '.join(clauses)}
           GROUP BY error_code, carrier ORDER BY calls_failed DESC LIMIT 100""",
        tuple(args),
    )


def campaign_sql(start: str, end: str, campaign_id: str | None = None):
    clause = "" if not campaign_id or campaign_id == "All" else " AND campaign_id = %s"
    args: list[Any] = [start, end]
    if clause:
        args.append(int(campaign_id))
    return (
        f"""SELECT bucket_time, campaign_id, calls_total, calls_answered,
                  calls_connected, technical_failures, business_failures,
                  unknown_results, avg_duration, n_employees, is_imputed
           FROM public.call_timeseries_campaign
           WHERE bucket_time >= %s AND bucket_time < %s {clause}
           ORDER BY bucket_time, campaign_id""",
        tuple(args),
    )
