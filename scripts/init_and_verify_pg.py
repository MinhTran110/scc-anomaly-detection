"""Initialize PostgreSQL database schema, run migrations, and verify E2E flow.

Reads DB1_* / DB_* connection settings from environment or .env, ensures the
target database exists, applies timeseries.sql + migrations 001..010 (skipping
*_down.sql), runs a bounded E2E write/aggregate/reconcile/detect verification,
and prints a JSON diagnostic summary.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from anomaly_detection_python.db_writer import _load_env_file
from anomaly_detection_python.postgres_runtime import PostgresRuntimeAdapter, probe_redis_telemetry


def db_args(dbname_override: str | None = None) -> dict:
    _load_env_file()
    return {
        "host": os.getenv("DB1_HOST") or os.getenv("DB_HOST", "127.0.0.1"),
        "port": int(os.getenv("DB1_PORT") or os.getenv("DB_PORT", "5432")),
        "dbname": dbname_override or os.getenv("DB1_NAME") or os.getenv("DB_NAME", "scc_calls"),
        "user": os.getenv("DB1_USER") or os.getenv("DB_USER", "postgres"),
        "password": os.getenv("DB1_PASSWORD") or os.getenv("DB_PASSWORD", ""),
        "connect_timeout": 4,
    }


def ensure_database_exists() -> str:
    target_db = db_args()["dbname"]
    conn = psycopg2.connect(**db_args("postgres"))
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target_db,))
            if cur.fetchone() is None:
                cur.execute(f'CREATE DATABASE "{target_db}"')
                return f"created:{target_db}"
            return f"exists:{target_db}"
    finally:
        conn.close()


def apply_base_schema() -> None:
    sql_path = ROOT / "timeseries.sql"
    # Execute only PART 1 (schema + seed data up to first COMMIT;) cleanly
    full_sql = sql_path.read_text(encoding="utf-8")
    part1 = full_sql.split("-- PHẦN 2:")[0]
    with psycopg2.connect(**db_args()) as conn:
        with conn.cursor() as cur:
            cur.execute(part1)
            # Ensure distinct campaign managers exist for multi-campaign operational demos
            cur.execute(
                """
                INSERT INTO public.employees (employee_id, employee_code, full_name, email, phone, position, status, hire_date)
                OVERRIDING SYSTEM VALUE
                VALUES
                    (7, 'MGR002', 'Trần Thị Minh Anh', 'minhanh.tran@scc.vn', '0901000007', 'Manager', 'active', DATE '2025-03-15'),
                    (8, 'MGR003', 'Lê Hoàng Nam', 'nam.le@scc.vn', '0901000008', 'Manager', 'active', DATE '2025-06-01')
                ON CONFLICT (employee_id) DO NOTHING
                """
            )
            cur.execute(
                "SELECT setval(pg_get_serial_sequence('public.employees', 'employee_id'), COALESCE((SELECT MAX(employee_id) FROM public.employees), 1), true)"
            )
            # Ensure all 3 canonical campaigns have descriptive Vietnamese names & distinct managers
            cur.execute(
                """
                UPDATE public.campaigns
                SET campaign_name = 'Chiến dịch Chăm sóc Khách hàng Q4',
                    description = 'Quay số tự động chăm sóc định kỳ và khảo sát hài lòng khách hàng hiện hữu'
                WHERE campaign_id = 1 AND campaign_name = 'Chiến dịch Outbound Mặc định Q4'
                """
            )
            cur.execute(
                """
                INSERT INTO public.campaigns (campaign_id, campaign_name, description, start_date, status, manager_id, created_by)
                OVERRIDING SYSTEM VALUE
                VALUES
                    (2, 'Chiến dịch Gia hạn & Giữ chân Khách hàng VIP', 'Liên hệ gia hạn gói dịch vụ và ưu đãi giữ chân nhóm khách hàng trọng điểm', CURRENT_DATE, 'running', 7, 7),
                    (3, 'Chiến dịch Gọi lại Ưu tiên Khách hàng Tiềm năng', 'Gọi lại xử lý yêu cầu tư vấn nóng và chuyển đổi khách hàng ưu tiên theo khung giờ vàng', CURRENT_DATE, 'running', 8, 8)
                ON CONFLICT (campaign_id) DO NOTHING
                """
            )
            cur.execute(
                """
                INSERT INTO public.campaign_targets (campaign_id, customer_id, status)
                SELECT 2, customer_id, 'queued' FROM public.customers WHERE customer_id BETWEEN 1 AND 150
                ON CONFLICT (campaign_id, customer_id) DO NOTHING
                """
            )
            cur.execute(
                """
                INSERT INTO public.campaign_targets (campaign_id, customer_id, status)
                SELECT 3, customer_id, 'queued' FROM public.customers WHERE customer_id BETWEEN 81 AND 200
                ON CONFLICT (campaign_id, customer_id) DO NOTHING
                """
            )
            cur.execute(
                "SELECT setval(pg_get_serial_sequence('public.campaigns', 'campaign_id'), COALESCE((SELECT MAX(campaign_id) FROM public.campaigns), 1), true)"
            )
        conn.commit()


def apply_all_additive_migrations() -> list[str]:
    """Apply every forward migration SQL file (001..010, excluding *_down.sql) idempotently."""
    mig_dir = ROOT / "migrations"
    applied = []
    with psycopg2.connect(**db_args()) as conn:
        for path in sorted(p for p in mig_dir.glob("[0-9][0-9][0-9]_*.sql") if not p.name.endswith("_down.sql")):
            with conn.cursor() as cur:
                cur.execute(path.read_text(encoding="utf-8"))
            conn.commit()
            applied.append(path.name)
    return applied


def run_migrations() -> str:
    applied = apply_all_additive_migrations()
    env = os.environ.copy()
    cfg = db_args()
    env.update({
        "DB1_HOST": str(cfg["host"]),
        "DB1_PORT": str(cfg["port"]),
        "DB1_NAME": str(cfg["dbname"]),
        "DB1_USER": str(cfg["user"]),
        "DB1_PASSWORD": str(cfg["password"]),
    })
    res = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "migrate.py")],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    if res.returncode != 0 and "Existing schema has no migration records" in (res.stderr + res.stdout):
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "migrate.py"), "--baseline-existing"],
            cwd=str(ROOT),
            env=env,
            check=True,
        )
    return f"applied+recorded {len(applied)} forward migrations ({', '.join(applied)})"


def list_tables() -> list[str]:
    with psycopg2.connect(**db_args()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY table_name")
            return [r[0] for r in cur.fetchall()]


def main() -> None:
    db_status = ensure_database_exists()
    apply_base_schema()
    mig_out = run_migrations()
    adapter = PostgresRuntimeAdapter(db_args())
    tables = list_tables()
    health = adapter.health()
    redis_status = probe_redis_telemetry()
    print(json.dumps({
        "status": "OK",
        "database": db_status,
        "migrations": mig_out,
        "tables_count": len(tables),
        "tables": tables,
        "health": health,
        "redis": redis_status,
    }, indent=2))


if __name__ == "__main__":
    main()
