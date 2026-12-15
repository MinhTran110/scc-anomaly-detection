"""Reconcile latest Bytewax observations with PostgreSQL SQL baselines.

Read-only tool. It never writes PostgreSQL and never changes detector state.
Bytewax rows are first reduced to the highest revision per public grain:
window_start + scope + dimension.
"""
from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

try:
    import psycopg2
except ImportError:  # Allows latest_rows() to run in the host test environment.
    psycopg2 = None


def latest_rows(path: str) -> list[dict[str, Any]]:
    latest: dict[tuple[Any, ...], dict[str, Any]] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("kind") == "TOO_LATE_EVENT":
            continue
        key = (row.get("window_minutes"), row.get("window_start"), row.get("scope"), row.get("dimension"))
        old = latest.get(key)
        if old is None or int(row.get("revision", 0)) > int(old.get("revision", 0)):
            latest[key] = row
    return list(latest.values())


def _db_args() -> dict[str, Any]:
    return {
        "host": os.getenv("DB_HOST", "127.0.0.1"),
        "port": int(os.getenv("DB_PORT", "5433")),
        "dbname": os.getenv("DB_NAME", "scc_calls"),
        "user": os.getenv("DB_USER", "postgres"),
        "password": os.getenv("DB_PASSWORD", "postgrespassword"),
    }


def _metric_row(cur, start: datetime, end: datetime, scope: str, dimension: str | None) -> dict[str, int]:
    if scope == "SYSTEM":
        where, args = "", (start, end)
    else:
        where, args = " AND COALESCE(NULLIF(trim(carrier), ''), 'UNKNOWN') = %s", (start, end, dimension)
    cur.execute(f"""
        SELECT COUNT(*)::integer,
               COUNT(*) FILTER (WHERE result_code = 'ANSWERED')::integer,
               COUNT(*) FILTER (WHERE result_code = ANY(%s))::integer,
               COUNT(*) FILTER (WHERE result_code = ANY(%s))::integer,
               COUNT(*) FILTER (WHERE result_code = ANY(%s))::integer,
               COUNT(*) FILTER (WHERE result_code IS NOT NULL AND result_code <> ALL(%s))::integer
        FROM public.calls_stream
        WHERE start_time >= %s AND start_time < %s {where}
    """, (['ANSWERED'], ['ANSWERED','CALLBACK_REQUESTED','NOT_INTERESTED'], ['503_CONGESTION','500_SERVER_ERROR','504_GATEWAY_TIMEOUT','429_TOO_MANY_REQUESTS','408_REQUEST_TIMEOUT'], ['ANSWERED','CALLBACK_REQUESTED','NOT_INTERESTED','BUSY','NO_ANSWER','VOICEMAIL','WRONG_NUMBER','WRONG_NUMBER','503_CONGESTION','500_SERVER_ERROR','504_GATEWAY_TIMEOUT','429_TOO_MANY_REQUESTS','408_REQUEST_TIMEOUT','DROP_TRAFFIC'], *args))
    row = cur.fetchone()
    return dict(zip(("calls_total", "calls_answered", "calls_connected", "technical_failures", "business_failures", "unknown_results"), row))


def reconcile(path: str) -> dict[str, Any]:
    if psycopg2 is None:
        raise RuntimeError("psycopg2 is required for PostgreSQL reconciliation")
    rows = latest_rows(path)
    mismatches = []
    checked = 0
    conn = psycopg2.connect(**_db_args())
    try:
        with conn.cursor() as cur:
            for row in rows:
                start = datetime.fromisoformat(str(row["window_start"]).replace("Z", "+00:00")).replace(tzinfo=None)
                end = start + timedelta(minutes=int(row["window_minutes"]))
                expected = _metric_row(cur, start, end, row["scope"], row.get("dimension"))
                fields = ("calls_total", "calls_answered", "calls_connected", "technical_failures", "business_failures", "unknown_results")
                checked += 1
                for field in fields:
                    if int(row.get(field, 0)) != int(expected[field]):
                        mismatches.append({"window_minutes": row["window_minutes"], "window_start": row["window_start"], "scope": row["scope"], "dimension": row.get("dimension"), "field": field, "bytewax": row.get(field, 0), "sql_raw": expected[field]})
    finally:
        conn.close()
    return {"input_rows": len(rows), "checked_grains": checked, "mismatch_count": len(mismatches), "mismatches": mismatches[:100], "pass": not mismatches}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output_jsonl")
    parser.add_argument("--report", default=None)
    args = parser.parse_args()
    result = reconcile(args.output_jsonl)
    text = json.dumps(result, indent=2, sort_keys=True)
    print(text)
    if args.report:
        Path(args.report).write_text(text + "\n", encoding="utf-8")
    raise SystemExit(0 if result["pass"] else 1)


if __name__ == "__main__":
    main()
