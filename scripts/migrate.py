"""Apply SQL migrations in order and record checksums.

Usage: python scripts/migrate.py
The database connection is read from DB1_* (or DB_* fallback), matching
DBWriter. This script is intended for deployment jobs, not application startup.
"""

from __future__ import annotations

import hashlib
import os
import argparse
from pathlib import Path

import psycopg2


ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "migrations"


def connection_args():
    return {
        "host": os.getenv("DB1_HOST", os.getenv("DB_HOST", "localhost")),
        "port": int(os.getenv("DB1_PORT", os.getenv("DB_PORT", "5432"))),
        "dbname": os.getenv("DB1_NAME", os.getenv("DB_NAME", "scc_calls")),
        "user": os.getenv("DB1_USER", os.getenv("DB_USER", "postgres")),
        "password": os.getenv("DB1_PASSWORD", os.getenv("DB_PASSWORD", "")),
    }


def migration_files():
    return sorted(
        path for path in MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql")
        if not path.name.endswith("_down.sql")
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--baseline-existing",
        action="store_true",
        help="Record migrations without executing them for an already migrated database.",
    )
    args = parser.parse_args()
    with psycopg2.connect(**connection_args()) as conn:
        conn.autocommit = False
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS public.schema_migrations (
                    version VARCHAR(100) PRIMARY KEY,
                    applied_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
                    checksum VARCHAR(128) NOT NULL
                )
                """
            )
            cur.execute("SELECT version, checksum FROM public.schema_migrations")
            applied = dict(cur.fetchall())

        paths = migration_files()
        if not applied and not args.baseline_existing:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT to_regclass('public.calls_stream') IS NOT NULL
                       OR to_regclass('public.call_timeseries') IS NOT NULL
                    """
                )
                existing_schema = cur.fetchone()[0]
            if existing_schema:
                raise RuntimeError(
                    "Existing schema has no migration records. Run with "
                    "--baseline-existing after reviewing the database."
                )

        for path in paths:
            version = path.name.split("_", 1)[0]
            checksum = hashlib.sha256(path.read_bytes()).hexdigest()
            if version in applied:
                if applied[version] != checksum:
                    raise RuntimeError(f"Migration checksum changed: {path.name}")
                continue
            if args.baseline_existing:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO public.schema_migrations(version, checksum) VALUES (%s, %s)",
                        (version, checksum),
                    )
                conn.commit()
                print(f"baselined {path.name}")
                continue
            sql = path.read_text(encoding="utf-8")
            with conn.cursor() as cur:
                cur.execute(sql)
                cur.execute(
                    "INSERT INTO public.schema_migrations(version, checksum) VALUES (%s, %s)",
                    (version, checksum),
                )
            conn.commit()
            print(f"applied {path.name}")


if __name__ == "__main__":
    main()
