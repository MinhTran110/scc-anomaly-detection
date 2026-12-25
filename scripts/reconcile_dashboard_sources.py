"""Compare the legacy dashboard CSV snapshot with PostgreSQL by call_id.

This is an offline/read-only diagnostic. It never writes either source and
does not change producer, dashboard or database state.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter
from datetime import datetime, timezone

import psycopg2


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--db-host", default=os.getenv("DB_HOST", "db"))
    parser.add_argument("--db-port", type=int, default=int(os.getenv("DB_PORT", "5432")))
    parser.add_argument("--db-name", default=os.getenv("DB_NAME", "scc_calls"))
    parser.add_argument("--db-user", default=os.getenv("DB_USER", "postgres"))
    parser.add_argument("--db-password", default=os.getenv("DB_PASSWORD", "postgrespassword"))
    return parser.parse_args()


FIELDS = ("call_id", "start_time", "end_time", "duration", "result_code", "carrier")


def read_csv(path, start, end):
    records = []
    with open(path, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            event_time = row.get("start_time", "")
            if start <= event_time < end:
                records.append({field: row.get(field, "") for field in FIELDS})
    return records


def read_postgres(args, start, end):
    with psycopg2.connect(
        host=args.db_host,
        port=args.db_port,
        dbname=args.db_name,
        user=args.db_user,
        password=args.db_password,
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT call_id, start_time, end_time, duration, result_code, carrier
                   FROM public.calls_stream
                   WHERE start_time >= %s AND start_time < %s
                   ORDER BY call_id""",
                (start, end),
            )
            return [dict(zip(FIELDS, row)) for row in cursor.fetchall()]


def normal(value):
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    return "" if value is None else str(value)


def index(records):
    grouped = {}
    for record in records:
        key = normal(record["call_id"])
        grouped.setdefault(key, []).append({field: normal(record[field]) for field in FIELDS})
    return grouped


def main():
    args = parse_args()
    csv_records = read_csv(args.csv, args.start, args.end)
    postgres_records = read_postgres(args, args.start, args.end)
    csv_index = index(csv_records)
    postgres_index = index(postgres_records)
    csv_ids = set(csv_index)
    postgres_ids = set(postgres_index)
    common = csv_ids & postgres_ids
    duplicate_csv = {key: len(value) for key, value in csv_index.items() if len(value) > 1}
    duplicate_postgres = {key: len(value) for key, value in postgres_index.items() if len(value) > 1}
    payload_differences = []
    for call_id in sorted(common, key=lambda value: int(value) if value.isdigit() else value):
        csv_row = csv_index[call_id][0]
        postgres_row = postgres_index[call_id][0]
        differences = {
            field: {"csv": csv_row[field], "postgres": postgres_row[field]}
            for field in FIELDS[1:]
            if csv_row[field] != postgres_row[field]
        }
        if differences:
            payload_differences.append({"call_id": call_id, "differences": differences})

    def breakdown(records, field):
        return dict(sorted(Counter(normal(row[field]) for row in records).items()))

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": {
            "start": args.start,
            "end": args.end,
            "identity": "call_id",
            "event_time": "start_time",
            "timezone_policy": "naive timestamp values compared as UTC convention",
        },
        "sources": {
            "csv": args.csv,
            "postgres": "public.calls_stream",
            "postgres_connection": f"{args.db_host}:{args.db_port}/{args.db_name}",
        },
        "counts": {
            "csv_rows": len(csv_records),
            "postgres_rows": len(postgres_records),
            "csv_unique_call_ids": len(csv_ids),
            "postgres_unique_call_ids": len(postgres_ids),
            "matching_call_ids": len(common),
            "csv_only_call_ids": len(csv_ids - postgres_ids),
            "postgres_only_call_ids": len(postgres_ids - csv_ids),
        },
        "duplicates": {"csv": duplicate_csv, "postgres": duplicate_postgres},
        "payload_differences": {
            "count": len(payload_differences),
            "by_field": dict(Counter(field for row in payload_differences for field in row["differences"])),
            "sample": payload_differences[:100],
        },
        "breakdowns": {
            "csv_result_code": breakdown(csv_records, "result_code"),
            "postgres_result_code": breakdown(postgres_records, "result_code"),
            "csv_carrier": breakdown(csv_records, "carrier"),
            "postgres_carrier": breakdown(postgres_records, "carrier"),
        },
        "status": "RECONCILED_WITH_DIFFERENCES" if csv_ids != postgres_ids or payload_differences else "MATCH",
    }
    with open(args.output, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print(json.dumps({"status": report["status"], "counts": report["counts"], "payload_difference_count": len(payload_differences)}, indent=2))


if __name__ == "__main__":
    main()
