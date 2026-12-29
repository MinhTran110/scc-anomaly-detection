# db_writer.py
"""
SCC Outbound: Database Writer & Ingestion Module for PostgreSQL
Chức năng:
1. Kết nối an toàn tới PostgreSQL (Fault-tolerant, auto-reconnect, non-blocking).
2. Hỗ trợ ghi song song đa Database (Dual Write: DB1 container nội bộ & DB2 máy chủ ngoài).
3. Tự động đọc cấu hình từ .env hoặc biến môi trường (DB1_*, DB2_*).
4. Tự động khởi tạo bảng calls_stream và call_timeseries nếu chưa tồn tại.
5. Ghi nhận hàng loạt (Batch INSERT) cuộc gọi vào public.calls_stream (ON CONFLICT DO NOTHING).
6. Đồng bộ tổng hợp chuỗi thời gian 15-phút (15-min bucket aggregation) vào public.call_timeseries.
"""
import os
import time
from pathlib import Path
import logging
import math
from typing import List, Dict, Any, Optional
import psycopg2
from psycopg2.extras import execute_values

try:
    from result_mapping import (
        BUSINESS_FAILURE_RESULTS, CONNECTED_RESULTS, KNOWN_RESULT_CODES,
        TECHNICAL_FAILURE_RESULTS,
    )
except ImportError:
    from anomaly_detection_python.result_mapping import (
        BUSINESS_FAILURE_RESULTS, CONNECTED_RESULTS, KNOWN_RESULT_CODES,
        TECHNICAL_FAILURE_RESULTS,
    )
try:
    from cdr_contract import validate_cdr
except ImportError:
    from anomaly_detection_python.cdr_contract import validate_cdr

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

def _safe_int(val, default=0):
    if val is None:
        return default
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return int(f)
    except Exception:
        return default

def _load_env_file():
    """Tự động tìm và đọc file .env nếu biến môi trường chưa được nạp."""
    candidates = [
        Path(__file__).resolve().parent / ".env",
        Path(__file__).resolve().parent.parent / ".env",
        Path("/app/.env"),
        Path.cwd() / ".env"
    ]
    for p in candidates:
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            k, v = line.split("=", 1)
                            k = k.strip()
                            v = v.strip().strip("'\"")
                            os.environ.setdefault(k, v)
            except Exception:
                pass
            break

class DBWriter:
    def __init__(self):
        _load_env_file()

        # Cấu hình Mục tiêu 1 (DB1 - scc_postgres nội bộ container)
        db1_host = os.environ.get("DB1_HOST") or os.environ.get("DB_HOST", "db")
        db1_port_raw = os.environ.get("DB1_PORT") or os.environ.get("DB_PORT", "5432")
        db1_port = int(db1_port_raw)
        if db1_host == "db" and db1_port == 5433:
            db1_port = 5432

        db1_name = os.environ.get("DB1_NAME") or os.environ.get("DB_NAME", "scc_calls")
        db1_user = os.environ.get("DB1_USER") or os.environ.get("DB_USER", "postgres")
        db1_pass = os.environ.get("DB1_PASSWORD") or os.environ.get("DB_PASSWORD", "postgrespassword")

        self.targets: List[Dict[str, Any]] = [
            {
                "id": "DB1 [Container scc_calls]",
                "host": db1_host,
                "port": db1_port,
                "dbname": db1_name,
                "user": db1_user,
                "password": db1_pass,
                "conn": None,
                "initialized": False,
                "campaign_aggregation_available": None,
                "campaign_deferred_warning_emitted": False,
            }
        ]

        # Cấu hình Mục tiêu 2 (DB2 - Máy chủ ngoài, chỉ bật khi DB2_HOST khác rỗng)
        db2_host = os.environ.get("DB2_HOST", "").strip()
        if db2_host in ("host.docker.internal", "localhost", "127.0.0.1"):
            db2_host = "172.18.0.1"
        if db2_host:
            db2_port = int(os.environ.get("DB2_PORT", 5432))
            db2_name = os.environ.get("DB2_NAME", "postgres")
            db2_user = os.environ.get("DB2_USER", "postgres")
            db2_pass = os.environ.get("DB2_PASSWORD", "")
            self.targets.append({
                "id": "DB2 [MinhTQ70 / postgres:5432]",
                "host": db2_host,
                "port": db2_port,
                "dbname": db2_name,
                "user": db2_user,
                "password": db2_pass,
                "conn": None,
                "initialized": False,
                "campaign_aggregation_available": None,
                "campaign_deferred_warning_emitted": False,
            })

        logging.info(f"🔌 [DBWriter] Đã kích hoạt cơ chế ghi song song {len(self.targets)} Database mục tiêu.")
        self.last_batch_status: Dict[str, Dict[str, Any]] = {}

    def get_connection(self) -> Optional[Any]:
        """Tương thích ngược: Trả về kết nối chính (DB1)."""
        return self._get_target_connection(self.targets[0])

    def _get_target_connection(self, target: Dict[str, Any]) -> Optional[Any]:
        """Khởi tạo hoặc tái sử dụng kết nối tới 1 mục tiêu cụ thể với cơ chế tự phục hồi và tự phát hiện Docker/Host."""
        conn = target.get("conn")
        if conn is not None and conn.closed == 0:
            return conn

        # Cooldown check: nếu target từng thử thất bại, không thử lại liên tục trong 60s để tránh nghẽn luồng
        now_ts = time.time()
        last_failed = target.get("last_failed_ts", 0)
        if now_ts - last_failed < 60:
            return None

        # Danh sách địa chỉ (host, port) thử kết nối (hỗ trợ cả chạy trong Docker lẫn chạy trực tiếp ngoài Host)
        endpoints = [(target["host"], target["port"])]
        if target["host"] == "db":
            endpoints.extend([("172.18.0.2", 5432), ("127.0.0.1", 5433), ("localhost", 5433), ("127.0.0.1", 5432)])
        elif target["host"] in ("host.docker.internal", "172.24.102.52", "172.18.0.1"):
            endpoints.extend([("172.18.0.1", target["port"]), ("172.24.102.52", target["port"]), ("127.0.0.1", target["port"]), ("localhost", target["port"])])

        last_err = None
        for h, p in endpoints:
            try:
                conn = psycopg2.connect(
                    host=h,
                    port=p,
                    dbname=target["dbname"],
                    user=target["user"],
                    password=target["password"],
                    connect_timeout=1
                )
                conn.autocommit = True
                target["conn"] = conn
                target["active_host"] = h
                target["active_port"] = p
                target["last_failed_ts"] = 0
                if not target.get("initialized") and os.getenv("ALLOW_RUNTIME_SCHEMA_INIT", "false").lower() in {"1", "true", "yes"}:
                    self._ensure_tables(target)
                    target["initialized"] = True
                return conn
            except Exception as e:
                last_err = e

        target["last_failed_ts"] = time.time()
        logging.warning(f"⚠️ [DBWriter] Chưa thể kết nối {target['id']} ({target['host']}:{target['port']}/{target['dbname']}): {last_err} (sẽ thử lại sau 60s)")
        target["conn"] = None
        return None

    def _ensure_tables(self, target: Dict[str, Any]):
        """Đảm bảo các bảng cần thiết tồn tại trong Database mục tiêu."""
        conn = target.get("conn")
        if conn is None or conn.closed != 0:
            return
        try:
            with conn.cursor() as cur:
                cur.execute("""
                CREATE TABLE IF NOT EXISTS public.calls_stream (
                    call_id     bigint NOT NULL PRIMARY KEY,
                    start_time  timestamp without time zone,
                    end_time    timestamp without time zone,
                    duration    integer,
                    result_code character varying(50),
                    carrier     character varying(50) DEFAULT 'VIETTEL',
                    employee_id integer,
                    campaign_id integer
                );

                -- Bổ sung cột carrier nếu bảng đã tồn tại từ trước
                ALTER TABLE public.calls_stream ADD COLUMN IF NOT EXISTS carrier character varying(50) DEFAULT 'VIETTEL';
                ALTER TABLE public.calls_stream ADD COLUMN IF NOT EXISTS employee_id integer;
                ALTER TABLE public.calls_stream ADD COLUMN IF NOT EXISTS campaign_id integer;
                CREATE INDEX IF NOT EXISTS idx_calls_stream_start_time ON public.calls_stream (start_time);
                CREATE INDEX IF NOT EXISTS idx_calls_stream_start_campaign
                    ON public.calls_stream (start_time, campaign_id);
                DO $$
                BEGIN
                    IF to_regclass('public.employees') IS NOT NULL
                       AND NOT EXISTS (
                           SELECT 1 FROM pg_constraint
                           WHERE conname = 'fk_calls_stream_employee'
                             AND conrelid = 'public.calls_stream'::regclass
                       ) THEN
                        ALTER TABLE public.calls_stream
                            ADD CONSTRAINT fk_calls_stream_employee
                            FOREIGN KEY (employee_id)
                            REFERENCES public.employees(employee_id)
                            ON DELETE SET NULL;
                    END IF;
                END $$;

                CREATE TABLE IF NOT EXISTS public.call_timeseries (
                    bucket_time     timestamp without time zone NOT NULL PRIMARY KEY,
                    calls_total     integer NOT NULL DEFAULT 0,
                    calls_connected integer NOT NULL DEFAULT 0,
                    calls_failed    integer NOT NULL DEFAULT 0,
                    failed_carrier  character varying(50) NOT NULL DEFAULT '-',
                    specific_error  character varying(50) NOT NULL DEFAULT '-',
                    avg_duration    numeric(12, 2) NOT NULL DEFAULT 0.0,
                    n_employees     integer NOT NULL DEFAULT 0,
                    is_imputed      boolean NOT NULL DEFAULT false,
                    created_at      timestamp without time zone NOT NULL DEFAULT now()
                );

                CREATE TABLE IF NOT EXISTS public.call_timeseries_error_detail (
                    bucket_time timestamp without time zone NOT NULL,
                    carrier character varying(50) NOT NULL,
                    error_code character varying(50) NOT NULL,
                    calls_failed integer NOT NULL DEFAULT 0,
                    PRIMARY KEY (bucket_time, carrier, error_code)
                );
                CREATE INDEX IF NOT EXISTS idx_timeseries_error_detail_carrier_time
                    ON public.call_timeseries_error_detail (carrier, bucket_time);
                CREATE INDEX IF NOT EXISTS idx_timeseries_error_detail_error_time
                    ON public.call_timeseries_error_detail (error_code, bucket_time);

                CREATE TABLE IF NOT EXISTS public.call_timeseries_campaign (
                    bucket_time timestamp without time zone NOT NULL,
                    campaign_id integer NOT NULL DEFAULT 0,
                    calls_total integer NOT NULL DEFAULT 0,
                    calls_answered integer NOT NULL DEFAULT 0,
                    calls_connected integer NOT NULL DEFAULT 0,
                    technical_failures integer NOT NULL DEFAULT 0,
                    business_failures integer NOT NULL DEFAULT 0,
                    unknown_results integer NOT NULL DEFAULT 0,
                    avg_duration numeric(12, 2) NOT NULL DEFAULT 0.0,
                    n_employees integer NOT NULL DEFAULT 0,
                    is_imputed boolean NOT NULL DEFAULT false,
                    created_at timestamp without time zone NOT NULL DEFAULT now(),
                    PRIMARY KEY (bucket_time, campaign_id)
                );
                CREATE INDEX IF NOT EXISTS idx_timeseries_campaign_id_time
                    ON public.call_timeseries_campaign (campaign_id, bucket_time);

                -- Bổ sung các cột lỗi nếu bảng call_timeseries đã tồn tại
                ALTER TABLE public.call_timeseries ADD COLUMN IF NOT EXISTS calls_failed integer NOT NULL DEFAULT 0;
                ALTER TABLE public.call_timeseries ADD COLUMN IF NOT EXISTS failed_carrier character varying(50);
                ALTER TABLE public.call_timeseries ADD COLUMN IF NOT EXISTS specific_error character varying(50);
                ALTER TABLE public.call_timeseries ALTER COLUMN failed_carrier SET DEFAULT '-';
                ALTER TABLE public.call_timeseries ALTER COLUMN specific_error SET DEFAULT '-';
                ALTER TABLE public.call_timeseries ALTER COLUMN avg_duration SET DEFAULT 0.0;
                UPDATE public.call_timeseries
                SET failed_carrier = COALESCE(failed_carrier, '-'),
                    specific_error = COALESCE(specific_error, '-'),
                    avg_duration = COALESCE(avg_duration, 0.0)
                WHERE failed_carrier IS NULL OR specific_error IS NULL OR avg_duration IS NULL;
                ALTER TABLE public.call_timeseries ALTER COLUMN failed_carrier SET NOT NULL;
                ALTER TABLE public.call_timeseries ALTER COLUMN specific_error SET NOT NULL;
                ALTER TABLE public.call_timeseries ALTER COLUMN avg_duration SET NOT NULL;
                """)
            logging.info(f"✅ [DBWriter] Đã đảm bảo schema bảng sẵn sàng trên {target['id']}.")
        except Exception as e:
            logging.error(f"❌ [DBWriter] Lỗi khi tạo bảng trên {target['id']}: {e}")

    def save_calls_batch(self, records: List[Dict[str, Any]]) -> int:
        """Ghi nhận batch danh sách cuộc gọi song song vào tất cả các Database mục tiêu."""
        if not records:
            return 0

        # New producer records must carry a real employee mapping. Legacy raw
        # rows remain nullable and are handled by the migration/recovery path.
        records = [validate_cdr(record) for record in records]

        def payload(record, has_campaign_column=True):
            """Return the fields whose identity is defined by call_id."""
            base = (
                record["start_time"], record["end_time"], record["duration"],
                record["result_code"], record["carrier"], record["employee_id"],
            )
            if has_campaign_column:
                return base + (record.get("campaign_id"),)
            return base

        success_count = 0
        self.last_batch_status = {}
        for target in self.targets:
            conn = self._get_target_connection(target)
            if not conn:
                self.last_batch_status[target["id"]] = {"ok": False, "saved": 0, "error": "connection unavailable"}
                continue
            try:
                with conn.cursor() as cur:
                    # Older runtime databases intentionally do not have the
                    # proposed campaign column.  Detect that shape and keep
                    # the raw CDR write compatible without altering schema.
                    cur.execute(
                        """
                        SELECT EXISTS (
                            SELECT 1 FROM information_schema.columns
                            WHERE table_schema = 'public'
                              AND table_name = 'calls_stream'
                              AND column_name = 'campaign_id'
                        )
                        """
                    )
                    has_campaign_column = bool(cur.fetchone()[0])
                    if has_campaign_column:
                        query_stream = """
                        INSERT INTO public.calls_stream
                            (call_id, start_time, end_time, duration, result_code, carrier, employee_id, campaign_id)
                        VALUES %s ON CONFLICT (call_id) DO NOTHING;
                        """
                        data_tuples_stream = [
                            (_safe_int(r.get("call_id")), r["start_time"], r["end_time"], r["duration"],
                             r["result_code"], r["carrier"], _safe_int(r.get("employee_id")),
                             _safe_int(r.get("campaign_id")) if r.get("campaign_id") is not None else None)
                            for r in records
                        ]
                    else:
                        query_stream = """
                        INSERT INTO public.calls_stream
                            (call_id, start_time, end_time, duration, result_code, carrier, employee_id)
                        VALUES %s ON CONFLICT (call_id) DO NOTHING;
                        """
                        data_tuples_stream = [
                            (_safe_int(r.get("call_id")), r["start_time"], r["end_time"], r["duration"],
                             r["result_code"], r["carrier"], _safe_int(r.get("employee_id")))
                            for r in records
                        ]
                    incoming = {
                        _safe_int(record.get("call_id")): payload(record, has_campaign_column)
                        for record in records
                    }
                    campaign_ids = sorted({r["campaign_id"] for r in records if r.get("campaign_id") is not None})
                    if campaign_ids and has_campaign_column:
                        cur.execute("SELECT campaign_id FROM public.campaigns WHERE campaign_id = ANY(%s)", (campaign_ids,))
                        known_campaigns = {int(row[0]) for row in cur.fetchall()}
                        invalid_campaigns = sorted(set(campaign_ids) - known_campaigns)
                        if invalid_campaigns:
                            raise ValueError(
                                "Invalid campaign_id values; batch quarantined/rejected: "
                                f"{invalid_campaigns[:10]}"
                            )

                    # Detect conflicting replays before ON CONFLICT handling.
                    # An identical payload is an idempotent retry; a different
                    # payload for the same call_id is a data-integrity error.
                    existing_columns = "call_id, start_time, end_time, duration, result_code, carrier, employee_id"
                    if has_campaign_column:
                        existing_columns += ", campaign_id"
                    cur.execute(f"SELECT {existing_columns} FROM public.calls_stream WHERE call_id = ANY(%s)", (list(incoming.keys()),))
                    existing = {
                        int(row[0]): (
                            str(row[1]) if row[1] is not None else "",
                            str(row[2]) if row[2] is not None else "",
                            int(row[3]) if row[3] is not None else 0,
                            str(row[4]) if row[4] is not None else "UNKNOWN",
                            str(row[5]) if row[5] is not None else "VIETTEL",
                            int(row[6]) if row[6] is not None else 0,
                            *(([int(row[7]) if row[7] is not None else None]) if has_campaign_column else []),
                        )
                        for row in cur.fetchall()
                    }
                    conflicts = [
                        call_id for call_id, old_payload in existing.items()
                        if old_payload != incoming[call_id]
                    ]
                    if conflicts:
                        raise ValueError(
                            f"Conflicting payload for existing call_id values: {conflicts[:10]}"
                        )

                    # 1. Ghi vào calls_stream. Identical retries are ignored;
                    # conflicts were rejected above rather than hidden.
                    execute_values(cur, query_stream, data_tuples_stream)

                    # 2. Nếu là DB có bảng public.calls (như trên MinhTQ70), đồng bộ thẳng vào bảng calls
                    cur.execute("SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'calls';")
                    has_calls_table = cur.fetchone() is not None
                    if has_calls_table:
                        if "res_map" not in target:
                            cur.execute("SELECT result_code, result_id FROM public.call_results;")
                            target["res_map"] = dict(cur.fetchall())
                        res_map = target["res_map"]

                        if "valid_custs" not in target:
                            cur.execute("SELECT customer_id FROM public.campaign_targets WHERE campaign_id = 1;")
                            target["valid_custs"] = [row[0] for row in cur.fetchall()] or [1]
                        valid_custs = target["valid_custs"]

                        calls_tuples = [
                            (
                                _safe_int(r.get("call_id")),
                                _safe_int(r.get("campaign_id"), default=1) or 1,
                                valid_custs[_safe_int(r.get("customer_id", 1)) % len(valid_custs)],
                                _safe_int(r.get("employee_id", 2), default=2),
                                res_map.get(str(r.get("result_code")), 1),
                                str(r.get("start_time", "")),
                                str(r.get("end_time", "")),
                                _safe_int(r.get("duration", 0)),
                                str(r.get("carrier", "VIETTEL")),
                                "Simulated Call Event"
                            )
                            for r in records
                        ]
                        query_calls = """
                        INSERT INTO public.calls (call_id, campaign_id, customer_id, employee_id, result_id, start_time, end_time, duration, carrier, notes)
                        OVERRIDING SYSTEM VALUE
                        VALUES %s
                        ON CONFLICT (call_id) DO NOTHING;
                        """
                        execute_values(cur, query_calls, calls_tuples)

                success_count = len(data_tuples_stream)
                self.last_batch_status[target["id"]] = {"ok": True, "saved": len(data_tuples_stream), "error": None}
            except Exception as e:
                logging.error(f"❌ [DBWriter] Lỗi ghi batch cuộc gọi vào {target['id']}: {e}")
                self.last_batch_status[target["id"]] = {"ok": False, "saved": 0, "error": str(e)}
                try:
                    if target.get("conn") and not target["conn"].closed:
                        target["conn"].rollback()
                except Exception:
                    pass

        # A batch is reported successful only when every configured target
        # persisted it. A partial dual-write must remain retryable.
        if not self.last_batch_status or not all(item["ok"] for item in self.last_batch_status.values()):
            return 0
        return success_count

    def sync_timeseries_aggregation(self, affected_buckets=None) -> bool:
        """Refresh aggregates.

        Runtime callers must provide affected buckets.  A full rebuild remains
        available only through the explicit ``rebuild_all_timeseries`` method
        for controlled backfills and maintenance jobs.
        """
        if affected_buckets:
            return self._aggregate_affected_buckets(affected_buckets)
        logging.error("[DBWriter] Refusing implicit full aggregate rebuild; use rebuild_all_timeseries().")
        return False

    def sync_campaign_aggregation(self, affected_buckets=None) -> bool:
        """Rebuild campaign metrics independently from the P1.1 summary."""
        if not affected_buckets:
            logging.error("[DBWriter] Campaign aggregation requires affected buckets.")
            return False
        buckets = sorted({str(value) for value in affected_buckets})
        for target in self.targets:
            conn = self._get_target_connection(target)
            if not conn:
                continue
            if not self._campaign_aggregation_available(target, conn):
                return True
            try:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM public.call_timeseries_campaign WHERE bucket_time = ANY(%s::timestamp[])", (buckets,))
                    cur.execute(
                        """
                        INSERT INTO public.call_timeseries_campaign
                            (bucket_time, campaign_id, calls_total, calls_answered, calls_connected,
                             technical_failures, business_failures, unknown_results, avg_duration,
                             n_employees, is_imputed, created_at)
                        SELECT date_trunc('hour', start_time)
                               + floor(extract(minute FROM start_time) / 15) * interval '15 min',
                               COALESCE(campaign_id, 0), COUNT(*)::integer,
                               COUNT(*) FILTER (WHERE result_code = 'ANSWERED')::integer,
                               COUNT(*) FILTER (WHERE result_code = ANY(%s))::integer,
                               COUNT(*) FILTER (WHERE result_code = ANY(%s))::integer,
                               COUNT(*) FILTER (WHERE result_code = ANY(%s))::integer,
                               COUNT(*) FILTER (WHERE result_code IS NOT NULL AND result_code <> ALL(%s))::integer,
                               COALESCE(ROUND(AVG(duration)::numeric, 2), 0.0),
                               COUNT(DISTINCT employee_id) FILTER (WHERE employee_id IS NOT NULL)::integer,
                               false, now()
                        FROM public.calls_stream
                        WHERE start_time IS NOT NULL
                          AND date_trunc('hour', start_time)
                              + floor(extract(minute FROM start_time) / 15) * interval '15 min'
                              = ANY(%s::timestamp[])
                        GROUP BY 1, COALESCE(campaign_id, 0)
                        ON CONFLICT (bucket_time, campaign_id) DO UPDATE SET
                            calls_total = EXCLUDED.calls_total,
                            calls_answered = EXCLUDED.calls_answered,
                            calls_connected = EXCLUDED.calls_connected,
                            technical_failures = EXCLUDED.technical_failures,
                            business_failures = EXCLUDED.business_failures,
                            unknown_results = EXCLUDED.unknown_results,
                            avg_duration = EXCLUDED.avg_duration,
                            n_employees = EXCLUDED.n_employees,
                            created_at = EXCLUDED.created_at
                        """,
                        (list(CONNECTED_RESULTS), list(TECHNICAL_FAILURE_RESULTS),
                         list(BUSINESS_FAILURE_RESULTS), list(KNOWN_RESULT_CODES), buckets),
                    )
                return True
            except Exception as exc:
                logging.error("[DBWriter] Campaign aggregation failed on %s: %s", target["id"], exc)
                raise
        return False

    def _campaign_aggregation_available(self, target, conn) -> bool:
        """Cache whether the deferred campaign aggregate relation is present.

        The active runtime may intentionally predate campaign integration. A
        missing relation is therefore a capability boundary, not an
        aggregation failure. Other catalog/database errors are propagated.
        """
        cached = target.get("campaign_aggregation_available")
        if cached is not None:
            return bool(cached)
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.call_timeseries_campaign') IS NOT NULL")
            available = bool(cur.fetchone()[0])
        target["campaign_aggregation_available"] = available
        if not available and not target.get("campaign_deferred_warning_emitted"):
            logging.warning(
                "[DBWriter] Campaign integration DEFERRED for %s: "
                "public.call_timeseries_campaign is absent; skipping campaign aggregation.",
                target["id"],
            )
            target["campaign_deferred_warning_emitted"] = True
        return available

    def reconcile_campaign_aggregation(self, start_time, end_time):
        """Return campaign aggregate rows that differ from raw CDR counts."""
        for target in self.targets:
            conn = self._get_target_connection(target)
            if not conn:
                continue
            if not self._campaign_aggregation_available(target, conn):
                return []
            with conn.cursor() as cur:
                cur.execute(
                    """
                    WITH raw AS (
                        SELECT date_trunc('hour', start_time)
                               + floor(extract(minute FROM start_time) / 15) * interval '15 min' bucket_time,
                               COALESCE(campaign_id, 0) AS campaign_id, count(*)::integer calls_total
                        FROM public.calls_stream
                        WHERE start_time >= %s AND start_time < %s
                        GROUP BY 1, COALESCE(campaign_id, 0)
                    ), agg AS (
                        SELECT bucket_time, campaign_id, calls_total
                        FROM public.call_timeseries_campaign
                        WHERE bucket_time >= %s AND bucket_time < %s
                    )
                    SELECT COALESCE(r.bucket_time, a.bucket_time),
                           COALESCE(r.campaign_id, a.campaign_id),
                           r.calls_total, a.calls_total
                    FROM raw r FULL JOIN agg a USING (bucket_time, campaign_id)
                    WHERE r.calls_total IS DISTINCT FROM a.calls_total
                    ORDER BY 1, 2
                    """,
                    (start_time, end_time, start_time, end_time),
                )
                return cur.fetchall()
        return []

    def rebuild_all_timeseries(self) -> bool:
        """Explicit maintenance/backfill operation; never used by ingestion."""
        agg_query = """
        INSERT INTO public.call_timeseries (
            bucket_time,
            calls_total,
            calls_connected,
            calls_failed,
            failed_carrier,
            specific_error,
            avg_duration,
            n_employees,
            is_imputed,
            created_at
        )
        WITH max_call AS (
            -- Chỉ quét đến mốc thời gian cuộc gọi mới nhất đã phát sinh (không sinh trước tương lai)
            SELECT MAX(start_time) AS max_time FROM public.calls_stream
        ),
        distinct_days AS (
            SELECT DISTINCT date_trunc('day', start_time) AS work_day
            FROM public.calls_stream
            WHERE start_time IS NOT NULL
        ),
        buckets AS (
            SELECT 
                d.work_day + (s * interval '15 min') AS bucket_time
            FROM distinct_days d
            CROSS JOIN generate_series(32, 69) AS s
            CROSS JOIN max_call mc
            -- Chỉ tạo khung giờ đến thời điểm hiện tại của luồng cuộc gọi
            WHERE mc.max_time IS NOT NULL 
              AND (d.work_day + (s * interval '15 min')) <= mc.max_time
        ),
        call_agg AS (
            SELECT
                date_trunc('hour', start_time) 
                + floor(extract(minute FROM start_time) / 15) * interval '15 min' AS bucket_time,
                COUNT(call_id) AS calls_total,
                COUNT(call_id) FILTER (
                    WHERE result_code = ANY(%s)
                ) AS calls_connected,
                COUNT(call_id) FILTER (
                    WHERE result_code = ANY(%s)
                ) AS calls_failed,
                (ARRAY_AGG(carrier ORDER BY carrier) FILTER (WHERE result_code = ANY(%s)))[1] AS failed_carrier,
                (ARRAY_AGG(result_code ORDER BY result_code) FILTER (WHERE result_code = ANY(%s)))[1] AS specific_error,
                ROUND(AVG(duration), 2) AS avg_duration,
                COUNT(DISTINCT employee_id) FILTER (WHERE employee_id IS NOT NULL) AS n_employees
            FROM public.calls_stream
            WHERE start_time IS NOT NULL AND end_time IS NOT NULL
            GROUP BY 1
        )
        SELECT
            b.bucket_time,
            COALESCE(ca.calls_total, 0)      AS calls_total,
            COALESCE(ca.calls_connected, 0)  AS calls_connected,
            COALESCE(ca.calls_failed, 0)     AS calls_failed,
            COALESCE(ca.failed_carrier, '-') AS failed_carrier,
            COALESCE(ca.specific_error, '-') AS specific_error,
            COALESCE(ca.avg_duration, 0.0)   AS avg_duration,
            COALESCE(ca.n_employees, 0)      AS n_employees,
            (ca.calls_total IS NULL)         AS is_imputed,
            now()                            AS created_at
        FROM buckets b
        LEFT JOIN call_agg ca ON b.bucket_time = ca.bucket_time
        ON CONFLICT (bucket_time) DO UPDATE SET
            calls_total     = EXCLUDED.calls_total,
            calls_connected = EXCLUDED.calls_connected,
            calls_failed    = EXCLUDED.calls_failed,
            failed_carrier  = EXCLUDED.failed_carrier,
            specific_error  = EXCLUDED.specific_error,
            avg_duration    = EXCLUDED.avg_duration,
            n_employees     = EXCLUDED.n_employees,
            is_imputed      = EXCLUDED.is_imputed;
        """

        overall_ok = False
        for target in self.targets:
            conn = self._get_target_connection(target)
            if not conn:
                continue
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        agg_query,
                        (
                            list(CONNECTED_RESULTS),
                            list(TECHNICAL_FAILURE_RESULTS),
                            list(TECHNICAL_FAILURE_RESULTS),
                            list(TECHNICAL_FAILURE_RESULTS),
                        ),
                    )
                    self._rebuild_error_detail(target, cur)
                logging.info(f"📊 [DBWriter] Đã đồng bộ và tính toán xong chuỗi thời gian vào {target['id']}.")
                overall_ok = True
            except Exception as e:
                logging.error(f"❌ [DBWriter] Lỗi đồng bộ call_timeseries trên {target['id']}: {e}")

        return overall_ok

    def enqueue_rebuild_buckets(self, affected_buckets) -> bool:
        """Durably coalesce affected buckets for a future aggregate worker."""
        buckets = sorted({str(value) for value in affected_buckets if value is not None})
        if not buckets:
            return True
        ok = False
        for target in self.targets:
            conn = self._get_target_connection(target)
            if not conn:
                continue
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO public.aggregate_rebuild_queue
                            (bucket_time, status, requested_at, last_error)
                        SELECT unnest(%s::timestamp[]), 'PENDING', now(), NULL
                        ON CONFLICT (bucket_time) DO UPDATE SET
                            status = CASE
                                WHEN aggregate_rebuild_queue.status = 'PROCESSING'
                                THEN aggregate_rebuild_queue.status
                                ELSE 'PENDING'
                            END,
                            requested_at = now(),
                            last_error = NULL
                        """,
                        (buckets,),
                    )
                ok = True
            except Exception as exc:
                logging.error("[DBWriter] Failed to enqueue rebuild buckets on %s: %s", target["id"], exc)
        return ok

    def claim_rebuild_buckets(self, limit: int = 100):
        """Claim pending buckets with row locks for an aggregate worker."""
        limit = max(1, min(int(limit), 1000))
        for target in self.targets:
            conn = self._get_target_connection(target)
            if not conn:
                continue
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        WITH picked AS (
                            SELECT bucket_time
                            FROM public.aggregate_rebuild_queue
                            WHERE status = 'PENDING'
                            ORDER BY requested_at
                            FOR UPDATE SKIP LOCKED
                            LIMIT %s
                        )
                        UPDATE public.aggregate_rebuild_queue q
                        SET status = 'PROCESSING', locked_at = now(),
                            attempts = q.attempts + 1
                        FROM picked
                        WHERE q.bucket_time = picked.bucket_time
                        RETURNING q.bucket_time
                        """,
                        (limit,),
                    )
                    return [row[0] for row in cur.fetchall()]
            except Exception as exc:
                logging.error("[DBWriter] Failed to claim rebuild buckets on %s: %s", target["id"], exc)
        return []

    def finish_rebuild_buckets(self, buckets, error: str | None = None) -> bool:
        """Mark claimed buckets completed or retryable after worker execution."""
        values = sorted({str(value) for value in buckets if value is not None})
        if not values:
            return True
        status = 'FAILED' if error else 'COMPLETED'
        for target in self.targets:
            conn = self._get_target_connection(target)
            if not conn:
                continue
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE public.aggregate_rebuild_queue
                        SET status = %s,
                            completed_at = CASE WHEN %s = 'COMPLETED' THEN now() ELSE completed_at END,
                            last_error = %s
                        WHERE bucket_time = ANY(%s::timestamp[])
                        """,
                        (status, status, error, values),
                    )
                return True
            except Exception as exc:
                logging.error("[DBWriter] Failed to finish rebuild buckets on %s: %s", target["id"], exc)
        return False

    def process_rebuild_queue(self, limit: int = 100) -> bool:
        """Process one durable queue batch; intended for a separate worker."""
        buckets = self.claim_rebuild_buckets(limit)
        if not buckets:
            return True
        try:
            if not self._aggregate_affected_buckets(buckets):
                raise RuntimeError("affected-bucket aggregate failed")
            return self.finish_rebuild_buckets(buckets)
        except Exception as exc:
            self.finish_rebuild_buckets(buckets, str(exc))
            logging.exception("[DBWriter] Rebuild queue batch failed")
            return False

    @staticmethod
    def _rebuild_error_detail(target, cur):
        """Rebuild all detail rows for an explicit maintenance operation."""
        """Rebuild the detail aggregate from raw CDRs for full synchronization."""
        cur.execute("DELETE FROM public.call_timeseries_error_detail")
        cur.execute(
            """
            INSERT INTO public.call_timeseries_error_detail
                (bucket_time, carrier, error_code, calls_failed)
            SELECT date_trunc('hour', start_time)
                   + floor(extract(minute FROM start_time) / 15) * interval '15 min',
                   COALESCE(NULLIF(trim(carrier), ''), 'UNKNOWN'),
                   result_code,
                   COUNT(*)::integer
            FROM public.calls_stream
            WHERE start_time IS NOT NULL
              AND result_code = ANY(%s)
            GROUP BY 1, 2, 3
            ON CONFLICT (bucket_time, carrier, error_code)
            DO UPDATE SET calls_failed = EXCLUDED.calls_failed
            """,
            (list(TECHNICAL_FAILURE_RESULTS),),
        )

    def rebuild_timeseries(self, start_time, end_time) -> bool:
        """Rebuild every 15-minute bucket intersecting a half-open range."""
        buckets = []
        for target in self.targets:
            conn = self._get_target_connection(target)
            if not conn:
                continue
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT DISTINCT date_trunc('hour', start_time)
                        + floor(extract(minute FROM start_time) / 15) * interval '15 min'
                    FROM public.calls_stream
                    WHERE start_time >= date_trunc('hour', %s::timestamp)
                      + floor(extract(minute FROM %s::timestamp) / 15) * interval '15 min'
                      AND start_time < date_trunc('hour', %s::timestamp)
                      + ceil(extract(minute FROM %s::timestamp) / 15) * interval '15 min'
                    ORDER BY 1
                """, (start_time, start_time, end_time, end_time))
                buckets = [row[0] for row in cur.fetchall()]
            break
        return self._aggregate_affected_buckets(buckets)

    def reconcile_timeseries(self, start_time, end_time):
        """Return raw-vs-aggregate metric discrepancies without modifying data."""
        for target in self.targets:
            conn = self._get_target_connection(target)
            if not conn:
                continue
            with conn.cursor() as cur:
                cur.execute("""
                    WITH raw AS (
                        SELECT date_trunc('hour', start_time)
                               + floor(extract(minute FROM start_time) / 15) * interval '15 min' bucket_time,
                               count(*)::integer calls_total,
                               count(*) FILTER (WHERE result_code = ANY(%s))::integer calls_connected,
                               count(*) FILTER (WHERE result_code = ANY(%s))::integer calls_failed,
                               count(DISTINCT employee_id) FILTER (WHERE employee_id IS NOT NULL)::integer n_employees,
                               coalesce(round(avg(duration)::numeric, 2), 0.0) avg_duration
                        FROM public.calls_stream
                        WHERE start_time >= %s AND start_time < %s
                        GROUP BY 1
                    )
                    SELECT COALESCE(t.bucket_time, r.bucket_time) AS bucket_time,
                           t.calls_total, r.calls_total raw_calls_total,
                           t.calls_connected, r.calls_connected raw_calls_connected,
                           t.calls_failed, r.calls_failed raw_calls_failed,
                           t.n_employees, r.n_employees raw_n_employees,
                           t.avg_duration, r.avg_duration raw_avg_duration
                    FROM public.call_timeseries t FULL OUTER JOIN raw r USING (bucket_time)
                    WHERE ((t.bucket_time >= %s AND t.bucket_time < %s AND t.is_imputed = false)
                       OR (r.bucket_time >= %s AND r.bucket_time < %s))
                      AND (t.calls_total IS DISTINCT FROM r.calls_total
                        OR t.calls_connected IS DISTINCT FROM r.calls_connected
                        OR t.calls_failed IS DISTINCT FROM r.calls_failed
                        OR t.n_employees IS DISTINCT FROM r.n_employees
                        OR coalesce(t.avg_duration, 0) IS DISTINCT FROM coalesce(r.avg_duration, 0))
                    ORDER BY 1
                """, (list(CONNECTED_RESULTS), list(TECHNICAL_FAILURE_RESULTS),
                      start_time, end_time, start_time, end_time, start_time, end_time))
                return cur.fetchall()
        return []

    def reconcile_error_detail(self, start_time, end_time):
        """Return raw-vs-detail discrepancies without modifying either table."""
        for target in self.targets:
            conn = self._get_target_connection(target)
            if not conn:
                continue
            with conn.cursor() as cur:
                cur.execute(
                    """
                    WITH raw AS (
                        SELECT date_trunc('hour', start_time)
                               + floor(extract(minute FROM start_time) / 15) * interval '15 min' bucket_time,
                               COALESCE(NULLIF(trim(carrier), ''), 'UNKNOWN') carrier,
                               result_code error_code, count(*)::integer calls_failed
                        FROM public.calls_stream
                        WHERE start_time >= %s AND start_time < %s
                          AND result_code = ANY(%s)
                        GROUP BY 1, 2, 3
                    )
                    SELECT COALESCE(r.bucket_time, d.bucket_time),
                           COALESCE(r.carrier, d.carrier),
                           COALESCE(r.error_code, d.error_code),
                           r.calls_failed, d.calls_failed
                    FROM raw r
                    FULL JOIN public.call_timeseries_error_detail d
                      ON d.bucket_time = r.bucket_time
                     AND d.carrier = r.carrier
                     AND d.error_code = r.error_code
                    WHERE ((r.bucket_time >= %s AND r.bucket_time < %s)
                       OR (d.bucket_time >= %s AND d.bucket_time < %s))
                      AND r.calls_failed IS DISTINCT FROM d.calls_failed
                    """,
                    (start_time, end_time, list(TECHNICAL_FAILURE_RESULTS),
                     start_time, end_time, start_time, end_time),
                )
                return cur.fetchall()
        return []

    def reconcile_detail_rollups(self, start_time, end_time):
        """Return carrier/error rollup mismatches derived from detail rows."""
        for target in self.targets:
            conn = self._get_target_connection(target)
            if not conn:
                continue
            with conn.cursor() as cur:
                cur.execute(
                    """
                    WITH detail_total AS (
                        SELECT bucket_time, SUM(calls_failed)::integer AS detail_total
                        FROM public.call_timeseries_error_detail
                        WHERE bucket_time >= %s AND bucket_time < %s
                        GROUP BY bucket_time
                    ), summary AS (
                        SELECT bucket_time, calls_failed AS summary_total
                        FROM public.call_timeseries
                        WHERE bucket_time >= %s AND bucket_time < %s
                          AND is_imputed = false
                    )
                    SELECT s.bucket_time,
                           COALESCE(d.detail_total, 0), s.summary_total
                    FROM summary s LEFT JOIN detail_total d USING (bucket_time)
                    WHERE COALESCE(d.detail_total, 0) <> s.summary_total
                    ORDER BY 1
                    """,
                    (start_time, end_time, start_time, end_time),
                )
                return cur.fetchall()
        return []

    def _aggregate_affected_buckets(self, affected_buckets) -> bool:
        """Recalculate only supplied buckets from calls_stream, idempotently."""
        buckets = sorted({str(value) for value in affected_buckets})
        query = """
        WITH raw AS (
            SELECT date_trunc('hour', start_time)
                   + floor(extract(minute FROM start_time) / 15) * interval '15 min' AS bucket_time,
                   call_id, duration, carrier, result_code, employee_id
            FROM public.calls_stream
            WHERE start_time IS NOT NULL
              AND date_trunc('hour', start_time)
                  + floor(extract(minute FROM start_time) / 15) * interval '15 min'
                  = ANY(%s::timestamp[])
        ), top_err AS (
            SELECT DISTINCT ON (bucket_time)
                   bucket_time,
                   COALESCE(carrier, '-') AS failed_carrier,
                   COALESCE(result_code, '-') AS specific_error
            FROM (
                SELECT bucket_time, carrier, result_code, COUNT(*) AS err_cnt
                FROM raw
                WHERE result_code = ANY(%s)
                GROUP BY bucket_time, carrier, result_code
            ) ranked
            ORDER BY bucket_time, err_cnt DESC, carrier ASC, result_code ASC
        ), agg AS (
            SELECT bucket_time,
                   COUNT(*)::integer AS calls_total,
                   COUNT(*) FILTER (WHERE result_code = ANY(%s))::integer AS calls_connected,
                   COUNT(*) FILTER (WHERE result_code = ANY(%s))::integer AS calls_failed,
                   COALESCE(ROUND(AVG(duration)::numeric, 2), 0.0) AS avg_duration,
                   COUNT(DISTINCT employee_id) FILTER (WHERE employee_id IS NOT NULL)::integer AS n_employees
            FROM raw GROUP BY bucket_time
        ), requested AS (SELECT unnest(%s::timestamp[]) AS bucket_time)
        INSERT INTO public.call_timeseries
            (bucket_time, calls_total, calls_connected, calls_failed, failed_carrier,
             specific_error, avg_duration, n_employees, is_imputed, created_at)
        SELECT r.bucket_time, COALESCE(a.calls_total, 0), COALESCE(a.calls_connected, 0),
               COALESCE(a.calls_failed, 0), COALESCE(te.failed_carrier, '-'),
               COALESCE(te.specific_error, '-'), COALESCE(a.avg_duration, 0.0),
               COALESCE(a.n_employees, 0), (a.bucket_time IS NULL), now()
        FROM requested r
        LEFT JOIN agg a USING (bucket_time)
        LEFT JOIN top_err te USING (bucket_time)
        ON CONFLICT (bucket_time) DO UPDATE SET
            calls_total = EXCLUDED.calls_total,
            calls_connected = EXCLUDED.calls_connected,
            calls_failed = EXCLUDED.calls_failed,
            failed_carrier = EXCLUDED.failed_carrier,
            specific_error = EXCLUDED.specific_error,
            avg_duration = EXCLUDED.avg_duration,
            n_employees = EXCLUDED.n_employees,
            is_imputed = EXCLUDED.is_imputed,
            created_at = EXCLUDED.created_at
        """
        ok = False
        for target in self.targets:
            conn = self._get_target_connection(target)
            if not conn:
                continue
            try:
                with conn.cursor() as cur:
                    args = (buckets, list(TECHNICAL_FAILURE_RESULTS), list(CONNECTED_RESULTS),
                            list(TECHNICAL_FAILURE_RESULTS), buckets)
                    cur.execute(query, args)
                    cur.execute(
                        """
                        WITH detail AS (
                            SELECT date_trunc('hour', start_time)
                                   + floor(extract(minute FROM start_time) / 15) * interval '15 min' AS bucket_time,
                                   COALESCE(NULLIF(trim(carrier), ''), 'UNKNOWN') AS carrier,
                                   result_code AS error_code,
                                   COUNT(*)::integer AS calls_failed
                            FROM public.calls_stream
                            WHERE start_time IS NOT NULL
                              AND result_code = ANY(%s)
                              AND date_trunc('hour', start_time)
                                  + floor(extract(minute FROM start_time) / 15) * interval '15 min'
                                  = ANY(%s::timestamp[])
                            GROUP BY 1, 2, 3
                        ), requested AS (SELECT unnest(%s::timestamp[]) AS bucket_time)
                        DELETE FROM public.call_timeseries_error_detail d
                        WHERE d.bucket_time IN (SELECT bucket_time FROM requested)
                        """,
                        (list(TECHNICAL_FAILURE_RESULTS), buckets, buckets),
                    )
                    cur.execute(
                        """
                        INSERT INTO public.call_timeseries_error_detail
                            (bucket_time, carrier, error_code, calls_failed)
                        SELECT date_trunc('hour', start_time)
                               + floor(extract(minute FROM start_time) / 15) * interval '15 min',
                               COALESCE(NULLIF(trim(carrier), ''), 'UNKNOWN'),
                               result_code, COUNT(*)::integer
                        FROM public.calls_stream
                        WHERE start_time IS NOT NULL
                          AND result_code = ANY(%s)
                          AND date_trunc('hour', start_time)
                              + floor(extract(minute FROM start_time) / 15) * interval '15 min'
                              = ANY(%s::timestamp[])
                        GROUP BY 1, 2, 3
                        ON CONFLICT (bucket_time, carrier, error_code)
                        DO UPDATE SET calls_failed = EXCLUDED.calls_failed
                        """,
                        (list(TECHNICAL_FAILURE_RESULTS), buckets),
                    )
                if not self.sync_campaign_aggregation(buckets):
                    raise RuntimeError("campaign aggregate rebuild failed")
                ok = True
            except Exception as exc:
                logging.error("[DBWriter] Affected-bucket aggregation failed on %s: %s", target["id"], exc)
                raise
        return ok

if __name__ == "__main__":
    import sys
    print("🔄 Đang thực hiện Backfill & Đồng bộ chuỗi thời gian cho toàn bộ Database...")
    writer = DBWriter()
    ok = writer.rebuild_all_timeseries()
    if ok:
        print("✅ Backfill hoàn tất thành công! Mọi khung giờ thiếu trong quá khứ đã được bù đủ.")
    else:
        print("❌ Có lỗi xảy ra trong quá trình đồng bộ.")
        sys.exit(1)
