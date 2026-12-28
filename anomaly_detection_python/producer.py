# producer.py
"""
SCC Outbound: Continuous Multi-Day 15-Minute Bucket Call Event Producer
1. Phát sinh dữ liệu chuỗi thời gian liên tục theo từng KHUNG 15 PHÚT (38 khung: 08:00 -> 17:30).
2. Ghi đều đặn vào stream_buffer.csv: Mỗi lần cập nhật chỉ ghi đúng 1 hoặc 2 cuộc gọi, loại bỏ hiện tượng dồn 6 cuộc cùng một lúc.
3. Tự động chuyển ngày: Hết ngày 17:30 -> Chốt số liệu -> Gửi Báo Cáo Tổng Kết Telegram -> Chuyển sang ngày làm việc tiếp theo.
4. Kế hoạch sự cố ngẫu nhiên thực tế (Stochastic Anomaly Planner) cho từng ngày:
   - 70% cơ hội xuất hiện Đột biến lưu lượng chiến dịch (Traffic Spike P2).
   - 50% cơ hội xuất hiện Sập lưu lượng PBX (Traffic Collapse P1).
   - 60% cơ hội xuất hiện Bão lỗi nghẽn hạ tầng SIP Trunk 503 (Infrastructure Outage P1).
5. Tự động dọn dẹp bộ đệm giữ tối đa 10 ngày gần nhất để hệ thống luôn nhẹ và chạy nhanh.
"""
import sys
import os
import time
import json
import random
import gc
try:
    import resource
except ImportError:  # Windows does not ship POSIX resource module
    resource = None
from pathlib import Path
from datetime import datetime, timedelta
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from stream_engine import StreamEngine
from db_writer import DBWriter
try:
    from telegram_notifier import send_telegram_message
except ImportError:
    try:
        from anomaly_detection_python.telegram_notifier import send_telegram_message
    except ImportError:
        send_telegram_message = None

from daily_reporter import process_single_date, export_and_send_daily_report, HOURLY_PROFILE
try:
    from mock_cdr_scenarios import MockCDRGenerator, profile_names
except ImportError:
    from anomaly_detection_python.mock_cdr_scenarios import MockCDRGenerator, profile_names
try:
    from result_mapping import TECHNICAL_FAILURE_RESULTS
except ImportError:
    from anomaly_detection_python.result_mapping import TECHNICAL_FAILURE_RESULTS

DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
STREAM_FILE = DATA_DIR / "stream_buffer.csv"
SEED_FILE = DATA_DIR / "seed_historical_stream.csv"
SIGNAL_FILE = DATA_DIR / "reset_signal.flag"

stream_engine = StreamEngine()
db_writer = DBWriter()
RESULT_TYPES = ["ANSWERED", "NO_ANSWER", "BUSY", "CALLBACK_REQUESTED", "VOICEMAIL"]
CARRIERS = ["VIETTEL", "VNPT", "MOBIFONE"]


def generate_mock_day(*, day: datetime, seed: int = 20261217, profile: str = "legacy_compatible"):
    """Generate a deterministic synthetic day for fixtures/replay.

    This is the producer's supported data-diversity entry point. It does not
    publish or persist records; callers can choose the existing Redis/DB path.
    """
    return MockCDRGenerator(seed=seed, profile=profile).generate_day(day)

def get_next_business_day(cur_date):
    """Tính ngày làm việc tiếp theo (Bỏ qua Thứ Bảy và Chủ Nhật)."""
    next_d = cur_date + timedelta(days=1)
    while next_d.weekday() >= 5: # 5: Thứ 7, 6: Chủ Nhật
        next_d += timedelta(days=1)
    return next_d

def generate_day_anomaly_plan(sim_date):
    """
    Tạo kế hoạch sự cố ngẫu nhiên thực tế cho 1 ngày làm việc:
    - Đảm bảo mỗi ngày đều có cả 3 loại sự cố tiêu biểu:
      + Đột biến lưu lượng chiến dịch (P2 Spike, 🟡)
      + Sập tín hiệu cuộc gọi PBX (P1 Collapse, 🔴 chấm tròn đỏ)
      + Bão lỗi nghẽn hạ tầng SIP Trunk 503 (P1 Outage, 🚨)
    """
    plan = {
        "spike_buckets": set(),
        "collapse_buckets": set(),
        "outage_buckets": set(),
        "spike_volume": random.randint(700, 1100),
        "outage_volume": random.randint(250, 450),
        "outage_err_rate": round(random.uniform(0.35, 0.75), 2),
        "outage_carrier": random.choice(["VIETTEL", "VNPT", "MOBIFONE"]),
        "outage_error": random.choice(["503_CONGESTION", "500_SERVER_ERROR", "504_GATEWAY_TIMEOUT", "429_TOO_MANY_REQUESTS", "408_REQUEST_TIMEOUT"]),
    }

    # 1. P2 Traffic Spike: Xuất hiện trong các khung giờ cao điểm sáng hoặc chiều [9h, 10h, 14h, 15h]
    h_spike = random.choice([9, 10, 14, 15])
    m_spike = random.choice([0, 15, 30, 45])
    t_spike = sim_date.replace(hour=h_spike, minute=m_spike, second=0)
    plan["spike_buckets"].add(t_spike)
    if random.random() < 0.40: # 40% khả năng kéo dài 2 khung
        plan["spike_buckets"].add(t_spike + timedelta(minutes=15))

    # 2. P1 Traffic Collapse: Luôn có sự cố sập lưu lượng (về 0 cuộc) tại khung giờ làm việc cao điểm [10h, 11h, 15h, 16h]
    h_col = random.choice([10, 11, 15, 16])
    m_col = random.choice([0, 15, 30, 45])
    t_col = sim_date.replace(hour=h_col, minute=m_col, second=0)
    while t_col in plan["spike_buckets"]:
        h_col = random.choice([10, 11, 15, 16])
        m_col = (m_col + 15) % 60
        t_col = sim_date.replace(hour=h_col, minute=m_col, second=0)
    plan["collapse_buckets"].add(t_col)

    # 3. P1 SIP Trunk 503 Outage: Luôn có sự cố nghẽn mạng viễn thông trong các khung [13h, 14h]
    h_out = random.choice([13, 14])
    m_out = random.choice([0, 15, 30, 45])
    t_out = sim_date.replace(hour=h_out, minute=m_out, second=0)
    while t_out in plan["spike_buckets"] or t_out in plan["collapse_buckets"]:
        m_out = (m_out + 15) % 60
        t_out = sim_date.replace(hour=h_out, minute=m_out, second=0)
    plan["outage_buckets"].add(t_out)
    if random.random() < 0.40:
        next_out = t_out + timedelta(minutes=15)
        if next_out not in plan["spike_buckets"] and next_out not in plan["collapse_buckets"]:
            plan["outage_buckets"].add(next_out)

    return plan

def run_continuous_producer(bucket_delay_seconds: float = 3.5):
    """
    Producer chạy liên tục đa ngày qua vòng lặp vô hạn.
    Mỗi lần ghi vào buffer chỉ ghi đúng 1 hoặc 2 cuộc gọi đều đặn.
    Hết 17:30 tự động gửi báo cáo Telegram và nhảy sang ngày tiếp theo.
    """
    seed = int(os.getenv("MOCK_CDR_SEED", "20261217"))
    random.seed(seed)
    np.random.seed(seed % (2**32 - 1))
    profile = os.getenv("MOCK_CDR_PROFILE", "legacy_compatible")
    if profile not in profile_names():
        raise ValueError(f"Unknown MOCK_CDR_PROFILE={profile}; choose from {profile_names()}")
    producer_mode = os.getenv("PRODUCER_MODE", "dual_legacy").strip().lower()
    if producer_mode not in {"redis_only", "dual_legacy"}:
        raise ValueError(f"Unknown PRODUCER_MODE={producer_mode}; choose from ('redis_only', 'dual_legacy')")
    print("=" * 80)
    print("🚀 SCC OUTBOUND: PRODUCER CHUỖI THỜI GIAN ĐA NGÀY LIÊN TỤC KHỞI ĐỘNG")
    print(f"⏱ Tốc độ: 1 khung 15 phút / ~{bucket_delay_seconds}s (38 khung: 08:00 -> 17:30)")
    print(f"📁 Tệp buffer: {STREAM_FILE}")
    print(f"🎲 Mock profile: {profile} | deterministic seed: {seed} | mode: {producer_mode}")
    print("🌊 Chế độ ghi buffer: Đều đặn 1 - 2 cuộc gọi / lần cập nhật")
    print("=" * 80)

    # Runtime state comes from small indexed database queries.  The CSV and
    # seed files are retained as demo/export artifacts; they are never loaded
    # wholesale and are never used to backfill PostgreSQL on restart.
    print("⏭️ Bỏ qua đọc toàn bộ stream_buffer.csv và backfill dữ liệu lịch sử.")

    while True:
        # Kiểm tra cờ reset từ Dashboard
        if SIGNAL_FILE.exists():
            SIGNAL_FILE.unlink(missing_ok=True)
            print("🔄 Nhận tín hiệu Reset từ Dashboard! Khởi động lại luồng...")
            print("ℹ️ Reset chỉ khởi động lại trạng thái runtime; không khôi phục seed và không backfill lịch sử.")
            time.sleep(1)
            continue

        # Determine the next simulation point with bounded database queries.
        call_id = 100000
        sim_date = None
        start_bucket_idx = 0
        past_records = []
        # Do not retain every CDR for the whole simulated day. The durable
        # source for reporting/recovery is PostgreSQL; retaining the day in
        # Python caused avoidable memory growth on a constrained host.
        today_record_count = 0

        try:
            primary_conn = db_writer.get_connection()
            if primary_conn and primary_conn.closed == 0:
                with primary_conn.cursor() as cur:
                    cur.execute("SELECT COALESCE(MAX(call_id), 99999) + 1, MAX(start_time) FROM public.calls_stream")
                    row = cur.fetchone()
                call_id = int(row[0] or 100000)
                last_time = row[1]
            else:
                last_time = None

            if last_time:
                last_date = last_time.date()
                last_bucket = last_time.replace(minute=(last_time.minute // 15) * 15, second=0, microsecond=0)
                day_start = last_date.replace() if hasattr(last_date, "replace") else last_date
                # Continue the current simulated day after the last persisted
                # bucket. A completed day advances without scanning history.
                if last_bucket.hour >= 17 and last_bucket.minute >= 15:
                    next_day = get_next_business_day(last_date)
                    sim_date = datetime(next_day.year, next_day.month, next_day.day, 8, 0, 0)
                    start_bucket_idx = 0
                else:
                    sim_date = datetime(last_date.year, last_date.month, last_date.day, 8, 0, 0)
                    start_bucket_idx = max(0, int((last_bucket.hour * 60 + last_bucket.minute - 480) / 15))
        except Exception as e:
            print(f"⚠️ Lỗi đọc trạng thái DB ({e}), khởi tạo lại ngày mặc định 2026-10-08...")
            sim_date = datetime(2026, 10, 8, 8, 0, 0)
            start_bucket_idx = 0

        if sim_date is None:
            sim_date = datetime(2026, 10, 8, 8, 0, 0)

        # Lập kế hoạch sự cố ngẫu nhiên cho ngày này
        anomaly_plan = generate_day_anomaly_plan(sim_date)
        bucket_times = pd.date_range(sim_date, sim_date.replace(hour=17, minute=30), freq="15min")
        total_buckets = len(bucket_times) - 1 # Đúng 38 khung

        print("\n" + "=" * 75)
        print(f"📅 BẮT ĐẦU VẬN HÀNH NGÀY: {sim_date.strftime('%A, %d/%m/%Y')}")
        print(f"📊 Kế hoạch sự cố ngẫu nhiên:")
        print(f"   • Spike (P2): {[b.strftime('%H:%M') for b in sorted(anomaly_plan['spike_buckets'])] or 'Không có'}")
        print(f"   • Collapse (P1): {[b.strftime('%H:%M') for b in sorted(anomaly_plan['collapse_buckets'])] or 'Không có'}")
        print(f"   • Outage 503 (P1): {[b.strftime('%H:%M') for b in sorted(anomaly_plan['outage_buckets'])] or 'Không có'}")
        print("=" * 75)

        if start_bucket_idx == 0 and send_telegram_message:
            send_telegram_message(
                f"🚀 <b>[SCC OUTBOUND] BẮT ĐẦU MÔ PHỎNG NGÀY {sim_date.strftime('%d/%m/%Y (%A)')}</b>\n\n"
                "⏱ Luồng dữ liệu vận hành tuần tự theo từng khung 15 phút (08:00 - 17:30)...\n"
                "📡 Kết nối: Redis Stream & Real-time Anomaly Detection Engine."
            )

        day_notified = set()

        for idx in range(start_bucket_idx, total_buckets):
            # Kiểm tra tín hiệu reset đột xuất
            if SIGNAL_FILE.exists():
                print("🔄 Nhận tín hiệu Reset từ Dashboard giữa ngày!")
                break

            b_start = bucket_times[idx]
            b_end = bucket_times[idx + 1]
            cur_h = b_start.hour
            base_mu = HOURLY_PROFILE.get(str(cur_h), {}).get("mu", 4.0)

            # Phân loại trạng thái của khung hiện tại theo kế hoạch sự cố
            is_spike = b_start in anomaly_plan["spike_buckets"]
            is_collapse = b_start in anomaly_plan["collapse_buckets"]
            is_outage = b_start in anomaly_plan["outage_buckets"]

            if is_spike:
                n_calls = anomaly_plan["spike_volume"]
                err_ratio = 0.02
                tag = "🟡 [ĐỘT BIẾN TẢI P2]"
            elif is_collapse:
                n_calls = random.randint(0, 10)
                err_ratio = 0.0
                tag = "🔴 [SẬP LƯU LƯỢNG P1]"
            elif is_outage:
                n_calls = anomaly_plan["outage_volume"]
                err_ratio = anomaly_plan["outage_err_rate"]
                tag = "🚨 [NGHẼN 503 P1]"
            else:
                # Bình thường: dao động tự nhiên quanh mức kỳ vọng base_mu (100 - 400 cuộc theo khung giờ)
                base_sd = HOURLY_PROFILE.get(str(cur_h), {}).get("sd", 35.0)
                n_calls = max(50, int(round(np.random.normal(base_mu, base_sd))))
                err_ratio = float(np.clip(np.random.normal(0.02, 0.005), 0.01, 0.035))
                tag = "🟢 [BÌNH THƯỜNG]"

            # Sinh các cuộc gọi thuộc khung 15 phút này (thời gian phân bố đều).
            # The legacy branch remains byte-compatible; profiles beyond it
            # use the deterministic diversity generator for fixture/staging
            # runs without changing SQL metrics or thresholds.
            bucket_calls = []
            if profile != "legacy_compatible":
                generator = getattr(run_continuous_producer, "_diversity_generator", None)
                if generator is None or getattr(generator, "seed", None) != seed:
                    generator = MockCDRGenerator(seed=seed, profile=profile)
                    run_continuous_producer._diversity_generator = generator
                scenario = "TRAFFIC_SPIKE" if is_spike else "TRAFFIC_DROP" if is_collapse else "CARRIER_DEGRADATION" if is_outage else "NORMAL"
                bucket_calls, _ = generator.bucket_records(
                    b_start.to_pydatetime(), call_id_start=call_id, volume=n_calls, scenario=scenario,
                    outage_carrier=anomaly_plan.get("outage_carrier"),
                )
                call_id += len(bucket_calls)
            elif n_calls > 0:
                offsets = sorted([random.randint(5, 885) for _ in range(n_calls)])
                for off in offsets:
                    c_start = b_start + timedelta(seconds=off)
                    if is_outage and random.random() < err_ratio:
                        c_carrier = anomaly_plan["outage_carrier"]
                        res = anomaly_plan["outage_error"]
                        dur = random.randint(1, 3)
                    else:
                        c_carrier = random.choices(CARRIERS, weights=[0.55, 0.30, 0.15])[0]
                        if random.random() < err_ratio:
                            res = random.choice(["503_CONGESTION", "500_SERVER_ERROR", "504_GATEWAY_TIMEOUT", "429_TOO_MANY_REQUESTS", "408_REQUEST_TIMEOUT"])
                            dur = random.randint(1, 4)
                        else:
                            res = random.choices(RESULT_TYPES, weights=[0.55, 0.25, 0.10, 0.07, 0.03])[0]
                            dur = random.randint(30, 210) if res == "ANSWERED" else random.randint(5, 20)

                    rec = {
                        "call_id": call_id,
                        "campaign_id": 1,
                        "customer_id": random.randint(1, 100),
                        "employee_id": random.randint(2, 6),
                        "start_time": c_start.strftime("%Y-%m-%d %H:%M:%S"),
                        "end_time": (c_start + timedelta(seconds=dur)).strftime("%Y-%m-%d %H:%M:%S"),
                        "duration": dur,
                        "result_code": res,
                        "carrier": c_carrier
                    }
                    call_id += 1
                    bucket_calls.append(rec)

            # Process one bounded chunk at a time. Do not build a second list
            # containing all slices of the bucket.
            batch_size = 25
            n_chunks = (len(bucket_calls) + batch_size - 1) // batch_size
            sub_delay = bucket_delay_seconds / max(n_chunks, 1)

            if bucket_calls:
                for i in range(0, len(bucket_calls), batch_size):
                    chunk = bucket_calls[i : i + batch_size]
                    for rec in chunk:
                        if not stream_engine.publish_call(rec):
                            raise RuntimeError(f"Redis publish failed for call_id={rec.get('call_id')}")
                    if producer_mode == "redis_only":
                        # Decoupled production path: scc_worker is the sole
                        # canonical PostgreSQL writer & 15m aggregator.
                        today_record_count += len(chunk)
                    else:
                        # Legacy dual-write path for standalone producer runs
                        saved = db_writer.save_calls_batch(chunk)
                        if saved != len(chunk):
                            raise RuntimeError(
                                f"PostgreSQL persistence incomplete: saved={saved}, expected={len(chunk)}"
                            )
                        today_record_count += saved
                    time.sleep(sub_delay)
            else:
                time.sleep(bucket_delay_seconds)

            # Bản ghi lead tại b_end để Dashboard chốt khung 15 phút
            dummy_lead = {
                "call_id": call_id,
                "campaign_id": 1,
                "customer_id": 1,
                "employee_id": 2,
                "start_time": b_end.strftime("%Y-%m-%d %H:%M:%S"),
                "end_time": (b_end + timedelta(seconds=5)).strftime("%Y-%m-%d %H:%M:%S"),
                "duration": 5,
                "result_code": "ANSWERED",
                "carrier": "VIETTEL"
            }
            # Append incremental: file đã chứa lịch sử, chỉ ghi records mới của
            # bucket hiện tại. Cách cũ rewrite toàn bộ lịch sử mỗi bucket và
            # tạo một peak memory rất lớn khi buffer vượt hàng trăm nghìn dòng.
            new_records = bucket_calls + [dummy_lead]
            # Keep the existing CSV schema when appending. The buffer contains
            # campaign/customer/employee columns from the seed; appending a
            # shorter six-column row would shift start_time into the wrong
            # column and corrupt every subsequent dashboard read.
            buffer_columns = [
                "call_id", "start_time", "end_time", "duration", "result_code", "carrier",
                "campaign_id", "customer_id", "employee_id",
            ]
            normalized_records = [{
                    column: record.get(column, "")
                    for column in buffer_columns
                } for record in new_records]
            pd.DataFrame(normalized_records, columns=buffer_columns).to_csv(
                STREAM_FILE,
                mode="a",
                header=not STREAM_FILE.exists() or STREAM_FILE.stat().st_size < 100,
                index=False,
            )

            # Recalculate only the bucket just written in dual_legacy mode;
            # in redis_only mode, scc_worker owns aggregate_rebuild_queue.
            if producer_mode != "redis_only":
                db_writer.sync_timeseries_aggregation([b_start.to_pydatetime()])

            # Keep only the small statistic needed by the alert message before
            # releasing the full bucket CDR list below.
            system_errors = TECHNICAL_FAILURE_RESULTS
            bucket_error_count = sum(
                1 for record in bucket_calls
                if record.get("result_code") in system_errors
            )

            # Release per-bucket references before the next bucket. This is
            # deliberately explicit because the producer runs for many days.
            del normalized_records, new_records, bucket_calls
            gc.collect()
            if idx % 4 == 0 and resource is not None:
                rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
                print(f"[memory] producer_peak_rss_mb={rss_mb:.1f} bucket={idx + 1}/{total_buckets}")

            # Gửi cảnh báo Telegram nếu có sự cố phát sinh
            bucket_key = b_start.strftime("%Y-%m-%d %H:%M")
            if send_telegram_message and bucket_key not in day_notified:
                TELECOM_ERROR_METADATA = {
                    "503_CONGESTION": {
                        "title": "NGHẼN MẠCH SIP TRUNK (CONGESTION)",
                        "desc": "Hạ tầng tổng đài / Trunk của nhà mạng bị quá tải kênh đàm thoại",
                        "action": "Kích hoạt chuyển hướng SIP Route sang Trunk dự phòng | Hạ CPS auto-dialer"
                    },
                    "504_GATEWAY_TIMEOUT": {
                        "title": "HẾT THỜI GIAN CHỜ GATEWAY (GATEWAY TIMEOUT)",
                        "desc": "Gateway SBC quá 32s không nhận được bản tin SIP 180 Ringing/200 OK từ nhà mạng",
                        "action": "Kiểm tra IP Gateway, ping latency đường truyền kết nối trung kế"
                    },
                    "500_SERVER_ERROR": {
                        "title": "LỖI MÁY CHỦ NỘI BỘ NHÀ MẠNG (INTERNAL ERROR)",
                        "desc": "Core Softswitch hoặc Server SIP của đối tác bị sập dịch vụ hoặc lỗi nội bộ",
                        "action": "Ngắt tạm tuyến gọi qua Carrier này | Mở ticket khẩn cấp lên Hotline NOC đối tác"
                    },
                    "429_TOO_MANY_REQUESTS": {
                        "title": "VƯỢT ĐỊNH MỨC GỌI CPS (RATE LIMIT EXCEEDED)",
                        "desc": "Tần suất cuộc gọi đồng thời vượt quá hạn mức thuê bao / hợp đồng đã đăng ký",
                        "action": "Giảm tốc độ phát cuộc gọi trên Auto-dialer xuống dưới ngưỡng CPS trần"
                    },
                    "408_REQUEST_TIMEOUT": {
                        "title": "HẾT HẠN YÊU CẦU THIẾT LẬP (REQUEST TIMEOUT)",
                        "desc": "Đầu cuối hoặc trạm thu phát sóng không phản hồi yêu cầu thiết lập cuộc gọi",
                        "action": "Kiểm tra kết nối NAT/Firewall và chất lượng đường truyền vật lý"
                    }
                }

                if is_spike:
                    day_notified.add(bucket_key)
                    send_telegram_message(
                        f"🟡🟡🟡 <b>[SCC OUTBOUND - P2 WARNING: TĂNG TẢI ĐỘT BIẾN]</b> 🟡🟡🟡\n\n"
                        f"⏰ <b>Khung phát hiện:</b> <code>{b_start.strftime('%H:%M')} ({sim_date.strftime('%d/%m/%Y')})</code>\n"
                        f"📈 <b>Lưu lượng tăng vọt:</b> <b>{n_calls} cuộc / 15 phút</b> (Kỳ vọng: {base_mu:.0f} cuộc)\n"
                        f"❌ <b>Mã cảnh báo:</b> <code>TRAFFIC_SPIKE</code> (Đột biến tải chiến dịch gọi ra)\n"
                        f"ℹ️ <b>Bản chất:</b> Chiến dịch Marketing hoặc Auto-dialer tăng tốc độ gọi vượt ngưỡng thông thường.\n\n"
                        f"🛠 <b>HƯỚNG DẪN ĐIỀU PHỐI:</b>\n"
                        f"• Kiểm tra số kênh đàm thoại đồng thời (concurrent channels) trên Gateway SBC.\n"
                        f"• Điều phối thêm điện thoại viên trực ca tiếp nhận cuộc trả lời thành công.\n"
                        f"• <i>Mở SCC Dashboard > Tab 1 để kiểm soát tải kênh.</i>"
                    )
                elif is_collapse:
                    day_notified.add(bucket_key)
                    send_telegram_message(
                        f"🔴🔴🔴 <b>[SCC OUTBOUND - P1 ALERT: SẬP LƯU LƯỢNG PBX]</b> 🔴🔴🔴\n\n"
                        f"⏰ <b>Khung phát hiện:</b> <code>{b_start.strftime('%H:%M')} ({sim_date.strftime('%d/%m/%Y')})</code>\n"
                        f"🖥 <b>Hệ thống ảnh hưởng:</b> <b>Tổng đài Asterisk / FreePBX Outbound</b>\n"
                        f"❌ <b>Mã sự cố:</b> <code>DROP_TRAFFIC</code> (0 cuộc gọi / 15 phút, kỳ vọng: {base_mu:.0f} cuộc)\n"
                        f"📝 <b>Bản chất sự cố:</b> Mất kết nối trung kế vật lý hoặc dịch vụ phát cuộc gọi tự động bị crash.\n\n"
                        f"🛠 <b>HƯỚNG DẪN XỬ LÝ KHẨN CẤP:</b>\n"
                        f"• Kiểm tra dịch vụ tổng đài: <code>systemctl status asterisk</code>\n"
                        f"• Rà soát log lỗi trung kế tại <code>/var/log/asterisk/full</code>\n"
                        f"• <i>Mở SCC Dashboard > Tab 1 để theo dõi phục hồi lưu lượng.</i>"
                    )
                elif is_outage:
                    day_notified.add(bucket_key)
                    outage_carrier = anomaly_plan.get("outage_carrier", "VIETTEL")
                    outage_err = anomaly_plan.get("outage_error", "503_CONGESTION")
                    SYSTEM_ERRORS = TECHNICAL_FAILURE_RESULTS
                    n_err = bucket_error_count
                    pct_err = (n_err / n_calls * 100) if n_calls > 0 else 0
                    err_info = TELECOM_ERROR_METADATA.get(outage_err, {
                        "title": f"SỰ CỐ VIỄN THÔNG {outage_err}",
                        "desc": "Gián đoạn dịch vụ thoại kết nối nhà mạng",
                        "action": "Kiểm tra tuyến trung kế và liên hệ NOC nhà mạng"
                    })
                    send_telegram_message(
                        f"🚨🚨🚨 <b>[SCC OUTBOUND - P1 ALERT: {err_info['title']}]</b> 🚨🚨🚨\n\n"
                        f"⏰ <b>Khung phát hiện:</b> <code>{b_start.strftime('%H:%M')} ({sim_date.strftime('%d/%m/%Y')})</code>\n"
                        f"📡 <b>Nhà mạng ảnh hưởng:</b> <b>{outage_carrier}</b>\n"
                        f"❌ <b>Mã lỗi kỹ thuật:</b> <code>{outage_err}</code>\n"
                        f"📝 <b>Bản chất sự cố:</b> {err_info['desc']}\n"
                        f"📊 <b>Thống kê gián đoạn:</b> <b>{n_err}/{n_calls} cuộc lỗi ({pct_err:.1f}%)</b>\n\n"
                        f"🛠 <b>HƯỚNG DẪN XỬ LÝ KHẨN CẤP:</b>\n"
                        f"• {err_info['action']}\n"
                        f"• <i>Mở SCC Dashboard > Tab 1 để tra cứu chi tiết từng mã cuộc gọi (call_id) lỗi.</i>"
                    )

            print(f"[{b_start.strftime('%H:%M')} -> {b_end.strftime('%H:%M')}] Chốt khung {idx+1:2d}/38: {n_calls:2d} cuộc (chia {n_chunks} đợt tối đa {batch_size}) | {tag}")

        # Kiểm tra nếu vòng lặp kết thúc bình thường (đạt đủ 38 khung lúc 17:30)
        if not SIGNAL_FILE.exists():
            print("\n" + "=" * 75)
            print(f"🏁 [17:30 HẾT NGÀY LÀM VIỆC {sim_date.strftime('%d/%m/%Y')}] ĐÃ HOÀN TẤT 38 KHUNG GIỜ.")
            print("📊 Đang tổng hợp số liệu và gửi Báo Cáo Tổng Kết Ngày kèm ảnh qua Telegram...")
            
            # Tính toán time series và xuất báo cáo ảnh Telegram
            try:
                # Read only the completed simulation day from the durable raw
                # table for reporting. Never retain the whole day in memory
                # during production.
                primary_conn = db_writer.get_connection()
                df_today = pd.DataFrame()
                if primary_conn and primary_conn.closed == 0:
                    df_today = pd.read_sql_query(
                        """
                        SELECT call_id, start_time, end_time, duration,
                               result_code, carrier, employee_id
                        FROM public.calls_stream
                        WHERE start_time >= %s AND start_time < %s
                        ORDER BY start_time
                        """,
                        primary_conn,
                        params=(sim_date, sim_date + timedelta(days=1)),
                    )
                if not df_today.empty:
                    df_today["start_time"] = pd.to_datetime(df_today["start_time"])
                    df_today["bucket_time"] = df_today["start_time"].dt.floor("15min")
                    day_ts = process_single_date(df_today, sim_date.date(), is_live_today=False)
                    ok, desc, r_file = export_and_send_daily_report(sim_date.date(), day_ts, force=True)
                    print(f"📤 Kết quả gửi báo cáo tổng kết ngày: {desc} ({r_file.name})")
            except Exception as e:
                print(f"⚠️ Lỗi khi xuất báo cáo tổng kết ngày: {e}")

            # Each bucket was already recalculated after raw persistence. Do
            # not run a historical full-table sync at day end.
            print("✅ Bỏ qua full-table PostgreSQL sync; các bucket đã được cập nhật incremental.")

            # Đã vô hiệu hóa cơ chế cắt gọt 10 ngày để toàn bộ dữ liệu lịch sử
            # được tích lũy liên tục qua các ngày (ngày 11, 12, 13...) phục vụ Superset & Analytics.
            print(f"📊 [Dữ liệu tích lũy] Đã persist trong ngày: {today_record_count:,} cuộc gọi (Không cắt ngày cũ).")

            print("⏱ Tạm dừng 4s để Dashboard hoàn tất hiển thị, sau đó tự động chuyển sang ngày tiếp theo...")
            print("=" * 75 + "\n")
            time.sleep(4.0)

if __name__ == "__main__":
    run_continuous_producer()
