"""Small read-only API adapter for the React monitoring preview.

This adapter intentionally uses the existing PostgreSQL tables and Redis
runtime without creating schema, writing records, or activating alerting.
It is a local/staging bridge until the production API boundary is approved.
"""

from __future__ import annotations

import json
import os
import socket
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import psycopg2
import redis
try:
    from streaming.shadow_store import ShadowObservationStore
except ImportError:
    ShadowObservationStore = None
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
SHADOW_STORE_PATH = os.getenv("BYTEWAX_SHADOW_STORE_PATH", "/var/lib/bytewax/output/shadow.sqlite3")


def envelope(data, source="sql_aggregate", errors=None):
    return {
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
    return range_args(query.get("start", [None])[0], query.get("end", [None])[0])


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
    return {**rows_json(rows)[0], **rows_json(detail)[0], "range": {"start": start, "end": end}}


def timeseries(query):
    start, end = date_args(query)
    sql, args = timeseries_sql(start, end)
    rows = db_query(sql, args)
    return rows_json(rows)


def carriers(query):
    start, end = date_args(query)
    sql, args = carrier_sql(start, end, query.get("carrier", [None])[0])
    rows = db_query(sql, args)
    return rows_json(rows)


def errors(query):
    start, end = date_args(query)
    sql, args = error_sql(start, end, query.get("carrier", [None])[0], query.get("error_code", [None])[0])
    rows = db_query(sql, args)
    return rows_json(rows)


def shadow_observations(query):
    if ShadowObservationStore is None:
        return []
    final = query.get("finalized", ["all"])[0]
    finalized = None if final == "all" else final.lower() == "true"
    store = ShadowObservationStore(SHADOW_STORE_PATH)
    try:
        return store.latest(finalized=finalized, limit=min(int(query.get("limit", [500])[0]), 2000))
    finally:
        store.close()


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", os.getenv("API_ALLOW_ORIGIN", "http://localhost:5173"))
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
            elif parsed.path == "/api/v1/shadow/observations":
                payload = envelope(shadow_observations(query), source="bytewax_shadow")
                payload["meta"]["official_baseline"] = "sql"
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
