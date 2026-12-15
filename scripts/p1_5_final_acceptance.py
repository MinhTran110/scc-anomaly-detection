"""Final P1.5 acceptance runner for a preserved live evidence run.

Read-only PostgreSQL validation. It compares the latest Bytewax revision with
an independently recomputed baseline from the exact call_id set present in
the evidence. It refuses to claim aggregate PASS when a bucket contains raw
CDRs outside that source set.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import psycopg2


TECHNICAL = {"503_CONGESTION", "500_SERVER_ERROR", "504_GATEWAY_TIMEOUT", "429_TOO_MANY_REQUESTS", "408_REQUEST_TIMEOUT"}
CONNECTED = {"ANSWERED", "CALLBACK_REQUESTED", "NOT_INTERESTED"}
BUSINESS = {"BUSY", "NO_ANSWER", "VOICEMAIL", "WRONG_NUMBER"}
KNOWN = TECHNICAL | CONNECTED | BUSINESS | {"DROP_TRAFFIC"}


def latest_rows(path: str) -> list[dict]:
    latest = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("kind") == "TOO_LATE_EVENT":
            continue
        key = (row.get("window_minutes"), row.get("window_start"), row.get("scope"), row.get("dimension"))
        if key not in latest or int(row.get("revision", 0)) > int(latest[key].get("revision", 0)):
            latest[key] = row
    return list(latest.values())


def db_args():
    return {"host": os.getenv("DB_HOST", "127.0.0.1"), "port": int(os.getenv("DB_PORT", "5433")), "dbname": os.getenv("DB_NAME", "scc_calls"), "user": os.getenv("DB_USER", "postgres"), "password": os.getenv("DB_PASSWORD", "postgrespassword")}


def raw_baseline(cur, call_ids: list[int], start: datetime, end: datetime, scope: str, dimension: str | None):
    where = "call_id = ANY(%s::bigint[]) AND start_time >= %s AND start_time < %s"
    args = (call_ids, start, end)
    if scope == "CARRIER":
        where += " AND COALESCE(NULLIF(trim(carrier), ''), 'UNKNOWN') = %s"
        args += (dimension,)
    elif scope == "ERROR_CODE":
        where += " AND result_code = %s"
        args += (dimension,)
    elif scope == "CARRIER_ERROR":
        carrier, error_code = str(dimension).split("|", 1)
        where += " AND COALESCE(NULLIF(trim(carrier), ''), 'UNKNOWN') = %s AND result_code = %s"
        args += (carrier, error_code)
    cur.execute(f"SELECT call_id, result_code, carrier FROM public.calls_stream WHERE {where}", args)
    rows = cur.fetchall()
    result = {
        "calls_total": len(rows),
        "calls_answered": sum(r[1] == "ANSWERED" for r in rows),
        "calls_connected": sum(r[1] in CONNECTED for r in rows),
        "technical_failures": sum(r[1] in TECHNICAL for r in rows),
        "business_failures": sum(r[1] in BUSINESS for r in rows),
        "unknown_results": sum(r[1] not in KNOWN for r in rows),
    }
    if scope in {"ERROR_CODE", "CARRIER_ERROR"}:
        result.update({"calls_answered": 0, "calls_connected": 0, "business_failures": 0, "unknown_results": 0, "error_count": len(rows)})
    return result


def run(evidence: str):
    output = Path(evidence) / "output/analytics.jsonl"
    rows = latest_rows(str(output))
    call_ids = sorted({int(json.loads(line)["call_id"]) for line in output.read_text().splitlines() if line.strip() and json.loads(line).get("call_id") is not None})
    mismatches = []
    buckets_with_external_rows = []
    checked = 0
    conn = psycopg2.connect(**db_args())
    try:
        with conn.cursor() as cur:
            for row in rows:
                start = datetime.fromisoformat(str(row["window_start"]).replace("Z", "+00:00")).replace(tzinfo=None)
                end = start + timedelta(minutes=int(row["window_minutes"]))
                cur.execute("SELECT COUNT(*) FROM public.calls_stream WHERE start_time >= %s AND start_time < %s", (start, end))
                all_rows = int(cur.fetchone()[0])
                expected = raw_baseline(cur, call_ids, start, end, row["scope"], row.get("dimension"))
                if all_rows != expected["calls_total"] and row["scope"] == "SYSTEM":
                    buckets_with_external_rows.append({"window_start": row["window_start"], "window_minutes": row["window_minutes"], "all_sql_raw": all_rows, "run_raw": expected["calls_total"]})
                fields = ("calls_total", "calls_answered", "calls_connected", "technical_failures", "business_failures", "unknown_results")
                if row.get("scope") in {"ERROR_CODE", "CARRIER_ERROR"}:
                    fields += ("error_count",)
                for field in fields:
                    if int(row.get(field, 0)) != expected[field]:
                        mismatches.append({"window_start": row["window_start"], "window_minutes": row["window_minutes"], "scope": row["scope"], "dimension": row.get("dimension"), "field": field, "bytewax": row.get(field, 0), "raw_run": expected[field]})
                checked += 1
    finally:
        conn.close()
    ledger = sqlite3.connect(str(Path(evidence) / "recovery/source_ledger.sqlite3"))
    ledger_rows = ledger.execute("SELECT COUNT(*), COALESCE(SUM(materialized),0), COALESCE(SUM(acked),0) FROM source_ledger").fetchone()
    latency_path = Path(evidence) / "latency_report.json"
    return {"source_call_ids": len(call_ids), "latest_grains_checked": checked, "mismatch_count": len(mismatches), "mismatches": mismatches[:100], "buckets_with_external_rows": buckets_with_external_rows[:100], "ledger_rows": ledger_rows[0], "ledger_materialized": ledger_rows[1], "ledger_acked": ledger_rows[2], "latency_report_present": latency_path.exists(), "sql_aggregate_acceptance": not mismatches and not buckets_with_external_rows, "overall_pass": not mismatches and not buckets_with_external_rows and ledger_rows[0] == ledger_rows[1] == ledger_rows[2] and latency_path.exists()}


def main():
    parser = argparse.ArgumentParser(); parser.add_argument("evidence"); parser.add_argument("--report", required=True); args = parser.parse_args()
    result = run(args.evidence); Path(args.report).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(0 if result["overall_pass"] else 1)


if __name__ == "__main__":
    main()
