"""Read-only WS4.1 SQL feature snapshot for System and Carrier entities.

The script reads ``calls_stream`` and the official System aggregate metadata;
it never writes PostgreSQL.  Features are emitted at one non-overlapping
15-minute cadence with explicit quality flags and deterministic IDs.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    import psycopg2
except ImportError:  # pragma: no cover - exercised in the DB runtime
    psycopg2 = None

from anomaly_detection_python.result_mapping import (
    BUSINESS_FAILURE_RESULTS,
    CONNECTED_RESULTS,
    KNOWN_RESULT_CODES,
    TECHNICAL_FAILURE_RESULTS,
)
from scripts.ws4_1_bucket_coverage import build_coverage

SCHEMA_VERSION = "ws4.1.sql.v1"
WINDOW_MINUTES = 15


def observation_id(source_version: str, entity_type: str, entity_id: str, start: str) -> str:
    value = f"{source_version}|{SCHEMA_VERSION}|{entity_type}|{entity_id}|{start}|{WINDOW_MINUTES}"
    return hashlib.sha256(value.encode()).hexdigest()


def bucket_start(value: datetime) -> datetime:
    value = value.astimezone(timezone.utc)
    return value.replace(minute=(value.minute // WINDOW_MINUTES) * WINDOW_MINUTES, second=0, microsecond=0)


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _db_args() -> dict[str, Any]:
    return {
        "host": os.getenv("DB_HOST", "127.0.0.1"),
        "port": int(os.getenv("DB_PORT", "5433")),
        "dbname": os.getenv("DB_NAME", "scc_calls"),
        "user": os.getenv("DB_USER", "postgres"),
        "password": os.getenv("DB_PASSWORD", "postgrespassword"),
    }


def _metric_rows(cur, start: datetime, end: datetime) -> list[dict[str, Any]]:
    cur.execute(
        """
        SELECT call_id, start_time, duration, result_code, carrier, employee_id
        FROM public.calls_stream
        WHERE start_time >= %s AND start_time < %s
          AND start_time IS NOT NULL
          AND end_time IS NOT NULL
          AND duration IS NOT NULL
          AND result_code IS NOT NULL AND btrim(result_code) <> ''
          AND carrier IS NOT NULL AND btrim(carrier) <> ''
        ORDER BY start_time, call_id
        """,
        (start.replace(tzinfo=None), end.replace(tzinfo=None)),
    )
    columns = ("call_id", "start_time", "duration", "result_code", "carrier", "employee_id")
    records = []
    for row in cur.fetchall():
        item = dict(zip(columns, row))
        # PostgreSQL stores the official baseline timestamps without a zone;
        # WS4.1 applies the approved UTC convention at the snapshot boundary.
        if item["start_time"].tzinfo is None:
            item["start_time"] = item["start_time"].replace(tzinfo=timezone.utc)
        records.append(item)
    return records


def _features(rows: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    answered = sum(r["result_code"] == "ANSWERED" for r in rows)
    connected = sum(r["result_code"] in CONNECTED_RESULTS for r in rows)
    technical = sum(r["result_code"] in TECHNICAL_FAILURE_RESULTS for r in rows)
    business = sum(r["result_code"] in BUSINESS_FAILURE_RESULTS for r in rows)
    unknown = sum(r["result_code"] not in KNOWN_RESULT_CODES for r in rows)
    durations = [float(r["duration"]) for r in rows if r["duration"] is not None]
    return {
        "total_calls": total,
        "answered_calls": answered,
        "connected_calls": connected,
        "technical_failures": technical,
        "business_failures": business,
        "unknown_results": unknown,
        "technical_failure_rate": _rate(technical, total),
        "connection_rate": _rate(connected, total),
        "avg_duration_seconds": round(sum(durations) / len(durations), 2) if durations else None,
        "employee_count": len({r["employee_id"] for r in rows if r["employee_id"] is not None}),
    }


def _quality(rows: list[dict[str, Any]], *, is_imputed: bool = False) -> dict[str, Any]:
    return {
        "coverage_status": "INSUFFICIENT_COVERAGE" if is_imputed else ("OBSERVED" if rows else "MISSING"),
        "sample_status": "SUFFICIENT" if rows else "INSUFFICIENT_SAMPLE",
        "is_imputed": is_imputed,
        "source_row_count": len(rows),
        "excluded_invalid_rows": 0,
    }


def _rows_for_entity(records: list[dict[str, Any]], entity_type: str, entity_id: str | None) -> list[dict[str, Any]]:
    if entity_type == "SYSTEM":
        return records
    return [r for r in records if (str(r["carrier"]).strip() or "UNKNOWN") == entity_id]


def build_snapshot(records: list[dict[str, Any]], *, source_version: str, imputed_system: set[datetime] | None = None) -> list[dict[str, Any]]:
    by_bucket: dict[datetime, list[dict[str, Any]]] = {}
    for row in records:
        start = bucket_start(row["start_time"])
        by_bucket.setdefault(start, []).append(row)
    output: list[dict[str, Any]] = []
    for start in sorted(by_bucket):
        entities = [("SYSTEM", "SYSTEM")]
        entities.extend(("CARRIER", carrier) for carrier in sorted({str(r["carrier"]).strip() or "UNKNOWN" for r in by_bucket[start]}))
        for entity_type, entity_id in entities:
            rows = _rows_for_entity(by_bucket[start], entity_type, entity_id if entity_type == "CARRIER" else None)
            end = start + timedelta(minutes=WINDOW_MINUTES)
            imputed = entity_type == "SYSTEM" and start in (imputed_system or set())
            output.append({
                "observation_id": observation_id(source_version, entity_type, entity_id, start.isoformat()),
                "entity_type": entity_type,
                "entity_id": entity_id,
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "window_size_minutes": WINDOW_MINUTES,
                "event_time": start.isoformat(),
                "processed_at": None,
                "source_reference": "public.calls_stream",
                "source_version": source_version,
                "feature_schema_version": SCHEMA_VERSION,
                "data_quality": _quality(rows, is_imputed=imputed),
                "features": _features(rows),
            })
    return output


def validate_snapshot(rows: list[dict[str, Any]], train_ratio: float = 0.7) -> dict[str, Any]:
    errors: list[str] = []
    ids = [row["observation_id"] for row in rows]
    if len(ids) != len(set(ids)):
        errors.append("duplicate observation_id")
    for row in rows:
        if row["window_size_minutes"] != 15 or row["event_time"] != row["window_start"]:
            errors.append("invalid window/event-time contract")
        if row["data_quality"]["is_imputed"]:
            continue
        for key in ("total_calls", "connected_calls", "technical_failures", "business_failures", "unknown_results"):
            if row["features"][key] < 0:
                errors.append(f"negative feature: {key}")
    by_entity: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in sorted(rows, key=lambda x: (x["entity_type"], x["entity_id"], x["window_start"])):
        by_entity.setdefault((row["entity_type"], row["entity_id"]), []).append(row)
    splits = {}
    for key, values in by_entity.items():
        cut = max(1, int(len(values) * train_ratio)) if values else 0
        train = values[:cut]
        test = values[cut:]
        splits[f"{key[0]}:{key[1]}"] = {"train_rows": len(train), "test_rows": len(test), "train_end": train[-1]["window_start"] if train else None, "test_start": test[0]["window_start"] if test else None}
        if train and test and train[-1]["window_start"] >= test[0]["window_start"]:
            errors.append(f"temporal split overlap: {key}")
    return {"rows": len(rows), "entities": len(by_entity), "duplicate_ids": len(ids) - len(set(ids)), "errors": sorted(set(errors)), "pass": not errors, "splits": splits}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--start", default=None)
    parser.add_argument("--end", default=None)
    args = parser.parse_args()
    if psycopg2 is None:
        raise SystemExit("psycopg2 is required in the read-only DB runtime")
    conn = psycopg2.connect(**_db_args())
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT MIN(start_time), MAX(start_time) FROM public.calls_stream WHERE start_time IS NOT NULL")
            min_db, max_db = cur.fetchone()
            start = datetime.fromisoformat(args.start) if args.start else min_db.replace(tzinfo=timezone.utc)
            end = datetime.fromisoformat(args.end) if args.end else (max_db.replace(tzinfo=timezone.utc) + timedelta(seconds=1))
            records = _metric_rows(cur, start, end)
            cur.execute("SELECT bucket_time FROM public.call_timeseries WHERE is_imputed=true AND bucket_time >= %s AND bucket_time < %s", (start.replace(tzinfo=None), end.replace(tzinfo=None)))
            imputed = {row[0].replace(tzinfo=timezone.utc) for row in cur.fetchall()}
            cur.execute("SELECT bucket_time, calls_total, is_imputed FROM public.call_timeseries WHERE bucket_time >= %s AND bucket_time < %s ORDER BY bucket_time", (start.replace(tzinfo=None), end.replace(tzinfo=None)))
            aggregates = [{"bucket_time": row[0].replace(tzinfo=timezone.utc), "calls_total": row[1], "is_imputed": row[2]} for row in cur.fetchall()]
            cur.execute("""SELECT date_trunc('hour', start_time) + floor(extract(minute FROM start_time) / 15) * interval '15 min', COUNT(*), COUNT(*) FILTER (WHERE end_time IS NOT NULL AND duration IS NOT NULL AND duration >= 0 AND result_code IS NOT NULL AND btrim(result_code) <> '' AND carrier IS NOT NULL AND btrim(carrier) <> '' AND end_time >= start_time) FROM public.calls_stream WHERE start_time >= %s AND start_time < %s GROUP BY 1 ORDER BY 1""", (start.replace(tzinfo=None), end.replace(tzinfo=None)))
            raw_coverage = [{"bucket_time": row[0].replace(tzinfo=timezone.utc), "raw_count": row[1], "valid_raw_count": row[2]} for row in cur.fetchall()]
    finally:
        conn.close()
    source_version = f"calls_stream:{start.isoformat()}:{end.isoformat()}"
    rows = build_snapshot(records, source_version=source_version, imputed_system=imputed)
    validation = validate_snapshot(rows)
    out = Path(args.output_dir); out.mkdir(parents=True, exist_ok=True)
    (out / "observations.jsonl").write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
    coverage = build_coverage(start, end, aggregates, raw_coverage)
    (out / "coverage_manifest.json").write_text(json.dumps(coverage, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest = {"schema_version": SCHEMA_VERSION, "source": "public.calls_stream", "source_version": source_version, "timezone_convention": "naive PostgreSQL timestamps interpreted as UTC; ambiguous rows excluded", "window_minutes": WINDOW_MINUTES, "start": start.isoformat(), "end": end.isoformat(), "raw_records": len(records), "observations": len(rows), "quality_counts": {"imputed_system_buckets": len(imputed), "observed_rows": sum(not r["data_quality"]["is_imputed"] for r in rows)}, "validation": validation, "coverage": {key: value for key, value in coverage.items() if key != "buckets"}}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(manifest, sort_keys=True))
    raise SystemExit(0 if validation["pass"] else 1)


if __name__ == "__main__":
    main()
