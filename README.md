# 📞 SCC Outbound: Real-Time Time-Series Pipeline & Anomaly Detection

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED.svg)](https://www.docker.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20Alpine-336791.svg)](https://www.postgresql.org/)
[![Redis](https://img.shields.io/badge/Redis-7.2%20Alpine-DC382D.svg)](https://redis.io/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.32.2-FF4B4B.svg)](https://streamlit.io/)
[![Bytewax](https://img.shields.io/badge/Bytewax-0.21.1%20(Shadow)-6B46C1.svg)](https://bytewax.io/)
[![React](https://img.shields.io/badge/React-Vite%20%2B%20TS%20(Preview)-61DAFB.svg)](https://react.dev/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **Hệ thống thu thập, tổng hợp chuỗi thời gian (Time-Series Pipeline), giám sát trực ban NOC và phát hiện bất thường đa tầng cho các cuộc gọi đi (Outbound Calls) từ trung tâm liên lạc SCC Contact Center.**

---

## 🏗️ Kiến Trúc Tổng Thể (3 Lớp Tách Biệt)

Hệ thống được tổ chức theo nguyên tắc **shadow-first**: giữ vững luồng tổng hợp SQL/PostgreSQL làm nguồn chuẩn chính thức (**Official Baseline**), đồng thời cô lập các nhánh mở rộng (Read-only API/React, Bytewax streaming, ML/Adaptive analytics) để kiểm chứng độc lập trước khi promote.

```mermaid
flowchart TB
    subgraph L1["1. LUỒNG VẬN HÀNH CHÍNH (Official Runtime)"]
        P["producer.py\n(Sinh CDR 38 khung 15p/ngày\n08:00-17:30, 3 nhà mạng)"]
        R["Redis Stream :6380\n(scc_call_stream)"]
        PG[("PostgreSQL :5433\ncalls_stream, calls,\ncall_timeseries,\ncall_timeseries_error_detail")]
        DR["daily_reporter.py\n(Wilson 95% + Bayes + 2.5σ\n+ Biểu đồ tổng kết 17:30)"]
        TG["Telegram Bot\n(Alert P1/P2 & Daily Report)"]
        ST["Streamlit NOC :8501\n(5 trang: Live, Incidents,\nAnalytics, Reports, Health)"]
        GF["Grafana :3000\n(SQL Observability)"]

        P -->|"XADD (cdr_contract)"| R
        P -->|"save_calls_batch + incremental 15m"| PG
        P -->|"Alert tức thời"| TG
        PG -->|"Tổng kết 17:30"| DR --> TG
        PG --> ST
        PG --> GF
    end

    subgraph L2["2. LỚP API READ-ONLY & REACT (Staging / Song song)"]
        API["api/read_only_api.py :8001\n(shared_dashboard_queries.py)"]
        FE["React + Vite :5173\n(Preview read-only qua /api)"]
        PG --> API --> FE
    end

    subgraph L3["3. LỚP SHADOW & OFFLINE RESEARCH (Cô lập)"]
        BW["Bytewax (profile p1_5)\nredis_shadow_flow.py\n(1m/5m/15m, watermark, late)"]
        SQ[("SQLite + JSONL\nsource_ledger.sqlite3\nshadow.sqlite3\nanalytics.jsonl")]
        SAPI["api/shadow_api.py :8002"]
        OFF["Offline Analytics (p1_8_evidence)\nAD-2 Temporal Baseline, AD-3 Matrix,\nML IF vs HST, AD-5 Controller"]

        R -->|"group: bytewax_shadow_v1"| BW --> SQ --> SAPI
        SQ -.->|"read-only"| API
        OFF -.->|"Hiển thị trong tab Analytics"| ST
    end
```

---

## 📈 Lộ Trình & Trạng Thái Các Giai Đoạn Cải Tiến

Chi tiết kế hoạch tổng thể xem tại [docs/CANONICAL_ROADMAP.md](docs/CANONICAL_ROADMAP.md) và [SYSTEM_CHANGE_REPORT.md](SYSTEM_CHANGE_REPORT.md).

| Nhóm / Giai đoạn | Phạm vi chính | Trạng thái |
| :--- | :--- | :--- |
| **P1.1 – Reliability & Data Contract** | Sửa lỗi OOM của `producer.py` (append incremental), chuẩn hóa `cdr_contract.py`, `result_mapping.py`, `canonical_metrics.py`, retry/pending Redis, phát hiện xung đột `call_id` và rebuild theo `affected_buckets`. | **Official / Active** |
| **P1.2 – Carrier & Error Rollups** | Bổ sung bảng `call_timeseries_error_detail` theo hạt `(bucket_time, carrier, error_code)` và các truy vấn đối soát raw vs aggregate. | **Official / Active** |
| **P1.3 – Campaign Aggregation** | Migration `006_add_campaign_aggregation.sql` và hàm `sync_campaign_aggregation`. Tự động bỏ qua an toàn nếu runtime DB chưa có cột `campaign_id`. | **Deferred (Runtime)** |
| **P1.4 – Detection Hardening** | Phát hiện mức nhà mạng (Wilson lower bound), state machine vòng đời sự cố (`CANDIDATE → PERSISTENT_CANDIDATE → RECOVERING → RESOLVED`), tương quan hệ thống và schema `007`/`008`. | **Shadow / Opt-in** |
| **P1.5 – P1.7 – Bytewax Streaming** | Pipeline event-time cô lập (1m/5m/15m, watermark, late correction, `source_ledger` SQLite + `fsync` trước `XACK`, `shadow_store.py`). Fixed-range replay đối soát khớp 100% với SQL (`669/418/10`). | **Shadow-Only (Closed w/ limitations)** |
| **P1.8 – Data Time Semantics** | Phân tách chế độ `ACCELERATED_SIMULATION` và `WALL_CLOCK_FIXTURE` (`time_mode.py`, `time_semantics.py`), bảo toàn `start_time` và gắn nhãn `FUTURE_DATED_EVENT`. | **Completed (Contract)** |
| **DDE-1 → DDE-4 – Data Engineering** | Bộ sinh CDR tất định đa kịch bản (`mock_cdr_scenarios.py`), đối soát đa chiều Global/Carrier/Error, cửa sổ 1m/5m/15m + late revision, và phân tích thời lượng + **Golden Hour theo dữ liệu thực tế** (`duration_analytics.py`). | **Closed (Fixture Scope)** |
| **WS4.0–WS4.5 & AD-1–AD-5 – Adaptive / ML** | Đóng băng SQL feature snapshot (7.976 quan sát), audit P1.4, Temporal Baseline theo giờ/thứ (`temporal_baseline.py`), ma trận đánh giá kịch bản & độ trễ (`ad3_evaluation.py`), so sánh tách bạch 5 nhánh (`P1.4`, `AD-2`, `ML_IF_ONLY`, `ML_ENGINE_FULL`, `HST`), ADWIN drift + Learning Controller + Shadow Model Adaptation (`adwin_drift.py`, `learning_controller.py`, `model_adaptation.py`). | **Offline / Shadow-Only** |
| **Dashboard Unification, API & React** | Hợp nhất truy vấn chuẩn tại `shared_dashboard_queries.py`, bổ sung `api/read_only_api.py` (`:8001`), `api/shadow_api.py` (`:8002`), giao diện `frontend/` (React/Vite/TS) và chế độ staging `DASHBOARD_DATA_SOURCE=postgres` (`:8502`). | **Staging / Preview** |

---

## 🧩 Các Thành Phần Chính (System Components)

| Thành phần | Module / Dịch vụ | Vai trò & Chức năng |
| :--- | :--- | :--- |
| **Event Generator** | `anomaly_detection_python/producer.py`, `mock_cdr_scenarios.py` | Sinh luồng CDR 38 khung/ngày (08:00–17:30, T2–T6) theo chế độ `legacy_compatible` hoặc profile đa kịch bản tất định (`MOCK_CDR_PROFILE`, `MOCK_CDR_SEED`). |
| **Data Contract & Metrics** | `cdr_contract.py`, `result_mapping.py`, `canonical_metrics.py` | Xác thực CDR trước khi truyền/lưu; tách bạch `CONNECTED_RESULTS`, `BUSINESS_FAILURE_RESULTS`, `TECHNICAL_FAILURE_RESULTS` (5 mã SIP) và `DROP_TRAFFIC`. |
| **Message Broker** | `stream_engine.py` / `scc_redis` (`:6380`) | Đệm sự kiện trên Redis Stream (`scc_call_stream`), hỗ trợ Consumer Group, retry có giới hạn, đọc pending và `XAUTOCLAIM`. |
| **Storage & Reconciliation** | `db_writer.py` / `scc_postgres` (`:5433`) | Dual-write PostgreSQL, chống ghi đè xung đột `call_id`, tổng hợp incremental theo `affected_buckets` sang `call_timeseries` và `call_timeseries_error_detail`, cung cấp các hàm `reconcile_*`. |
| **Statistical & ML Analytics** | `daily_reporter.py`, `ml_inference_engine.py`, `entity_detection.py` | Quét ngưỡng động Wilson 95% + sàn mẫu + Z-score 2.5σ, xuất biểu đồ 17:30 gửi Telegram (`exported_reports.json`), cùng nhánh thử nghiệm Isolation Forest (`models/*.joblib`). |
| **NOC Dashboard (Streamlit)** | `dashboard_monitor.py`, `dashboard_data.py` (`:8501` / `:8502`) | Giao diện 5 trang: **Live Operations**, **Incidents** (Error Investigation + System Component Map), **Analytics** (kèm `Shadow Analytics Evidence`), **Reports** (ASR/ACD/SLA, Carrier Scorecard), **System Health**. |
| **Read-Only API & React** | `shared_dashboard_queries.py`, `api/read_only_api.py` (`:8001`), `frontend/` (`:5173`) | Cổng truy vấn read-only thống nhất từ PostgreSQL (và SQLite shadow) cho giao diện React preview; không ghi DB và không kích hoạt cảnh báo. |
| **Bytewax Shadow Pipeline** | `streaming/`, `Dockerfile.bytewax`, `api/shadow_api.py` (`:8002`) | Dịch vụ opt-in (`--profile p1_5`) xử lý event-time 1m/5m/15m, lưu durable ledger SQLite và đối soát song song với SQL official. |
| **Observability** | `grafana/` (`:3000`) | Dashboard Grafana kết nối trực tiếp PostgreSQL phục vụ theo dõi vận hành. |

---

## 🗄️ Cơ Sở Dữ Liệu & Migrations

- **Schema cốt lõi (`timeseries.sql`):**
  - Bảng quan hệ: `customers`, `employees`, `campaigns`, `campaign_targets`, `call_results`, `calls`.
  - Bảng luồng & chuỗi thời gian chính thức: `calls_stream`, `call_timeseries` (lưới 15 phút + zero-imputation), `call_timeseries_error_detail` (chi tiết theo nhà mạng & mã lỗi).
  - Tập mã lỗi kỹ thuật canonical (`TECHNICAL_FAILURE_RESULTS`): `503_CONGESTION`, `500_SERVER_ERROR`, `504_GATEWAY_TIMEOUT`, `429_TOO_MANY_REQUESTS`, `408_REQUEST_TIMEOUT`.
- **Migrations theo phiên bản (`migrations/`):**
  - `001_add_incidents.sql` — Bảng demo `incidents`.
  - `002_consistency_and_recovery.sql` & `003_calls_bigint_dependency_safe.sql` — Chuẩn hóa `calls.call_id` sang `BIGINT`, đồng bộ `employee_id` và default `NOT NULL`.
  - `004_add_timeseries_error_detail.sql` — Bảng `call_timeseries_error_detail`.
  - `005_aggregate_rebuild_control.sql` — Bảng `schema_migrations` và hàng đợi `aggregate_rebuild_queue`.
  - `006_add_campaign_aggregation.sql` — Cột `calls_stream.campaign_id` và bảng `call_timeseries_campaign` *(deferred ở runtime)*.
  - `007_ground_truth_review.sql` & `008_shadow_state_alert_latency.sql` — Các bảng review/shadow state/latency của P1.4 *(opt-in)*.
  - `009_add_model_adaptation_state.sql` & `010_add_adwin_checkpoints.sql` *(kèm script `_down.sql`)* — Trạng thái shadow model adaptation và checkpoint ADWIN của AD-5 *(opt-in)*.

> **Nguồn chuẩn Dashboard:** Qua đối soát thực tế ([SOURCE_UNIFICATION_CLOSURE_REPORT.md](docs/frontend/SOURCE_UNIFICATION_CLOSURE_REPORT.md)), PostgreSQL (`public.calls_stream` & `public.call_timeseries`) là nguồn dữ liệu canonical; `stream_buffer.csv` chỉ giữ vai trò buffer/chẩn đoán cũ.

---

## 📐 Ma Trận Phát Hiện Bất Thường (Official P1.4 Baseline)

`daily_reporter.py` đọc tham số từ `anomaly_detection_python/baseline_profile.json` và đánh giá trên từng khung 15 phút đã hoàn tất:

| Cấp độ | Sự cố | Điều kiện kích hoạt | Hành động trực ban (SOP) |
| :---: | :--- | :--- | :--- |
| **🔴 P1** | **Sập Lưu Lượng PBX** | `calls_total <= 15` VÀ `mu_h >= 50` trong giờ làm việc | Kiểm tra container/dịch vụ tổng đài PBX, auto-dialer và kết nối mạng nội bộ. |
| **🔴 P1** | **Lỗi Hạ Tầng SIP Trunk** | `error_rate >= dynamic_threshold` (Wilson 95%, kẹp `[0.08, 0.40]`) VÀ đạt sàn `MIN_CALL_FLOOR`, `MIN_FAIL_FLOOR` | Xác định nhà mạng & mã lỗi tại `call_timeseries_error_detail`, chuyển hướng Trunk dự phòng (Failover) và báo NOC đối tác. |
| **🟡 P2** | **Đột Biến Tải Chiến Dịch** | `calls_total >= upper_limit` HOẶC (`zscore >= 2.5` VÀ đạt sàn `MIN_SPIKE_VOLUME_FLOOR`) | Điều phối tốc độ quay số (pacing rate), kiểm tra số kênh đồng thời trên SBC và tài nguyên PBX. |
| **🟢 Normal** | **Bình Thường** | Các chỉ số nằm trong vùng an toàn | Tiếp tục giám sát tự động. |

---

## 📁 Cấu Trúc Thư Mục Dự Án

```text
scc-anomaly-detection/
├── docker-compose.yml                  # PostgreSQL 16, Redis 7.2, Dashboard, Producer, Read-only API, Grafana, Bytewax (profile p1_5)
├── Dockerfile                          # Image Python 3.11 cho Dashboard / Producer / Read-only API
├── Dockerfile.bytewax                  # Image riêng cho Bytewax 0.21.1 shadow pipeline
├── requirements.txt                    # Thư viện Python khóa phiên bản cho runtime chính
├── requirements-bytewax.txt            # Thư viện tách biệt cho Bytewax shadow
├── timeseries.sql                      # Schema PostgreSQL + seed data + truy vấn tổng hợp/đối soát
├── shared_dashboard_queries.py         # Tập truy vấn SQL read-only dùng chung cho API & Dashboard
├── SYSTEM_CHANGE_REPORT.md             # Báo cáo các thay đổi giao diện, producer và DB
│
├── anomaly_detection_python/           # Core pipeline, detection & offline analytics
│   ├── producer.py                     # Bộ sinh CDR + đẩy Redis + ghi DB incremental
│   ├── mock_cdr_scenarios.py           # Bộ sinh kịch bản CDR tất định (DDE-1/P1.8)
│   ├── cdr_contract.py                 # Xác thực & serialize hợp đồng CDR
│   ├── result_mapping.py               # Phân loại mã kết quả cuộc gọi canonical
│   ├── canonical_metrics.py            # Công thức đếm/tỷ lệ chuẩn dùng chung
│   ├── stream_engine.py                # Redis Stream client (XADD, XREADGROUP, XAUTOCLAIM, XACK)
│   ├── db_writer.py                    # Dual-write PostgreSQL, incremental aggregation & reconciliation
│   ├── daily_reporter.py               # Wilson 95%, Z-score 2.5σ, vẽ & gửi báo cáo ngày 17:30
│   ├── dashboard_monitor.py            # Streamlit NOC Dashboard (5 trang + Shadow Analytics)
│   ├── dashboard_data.py               # Helper truy vấn PostgreSQL giới hạn khung thời gian
│   ├── telegram_notifier.py            # Gửi cảnh báo HTML & ảnh PNG qua Telegram Webhook
│   ├── entity_detection.py             # Phát hiện shadow mức carrier & vòng đời sự cố (P1.4)
│   ├── p1_4_hardening.py / _repository.py # Hợp đồng review, latency & repository P1.4
│   ├── ml_baseline_trainer.py          # Huấn luyện baseline 24h -> baseline_profile.json
│   ├── ml_train_pipeline.py            # Pipeline huấn luyện Isolation Forest
│   ├── ml_inference_engine.py          # Suy luận thời gian thực Isolation Forest + fail-safe rules
│   ├── temporal_baseline.py            # Baseline theo giờ-trong-ngày & thứ-trong-tuần (AD-2)
│   ├── duration_analytics.py           # Phân tích thời lượng & Golden Hour theo dữ liệu (DDE-4)
│   ├── ad3_evaluation.py               # Đánh giá ground-truth, detection delay & recovery (AD-3)
│   ├── comparative_evaluation.py       # Khung so sánh tách bạch P1.4 / AD-2 / ML / HST
│   ├── adwin_drift.py                  # Phát hiện drift ADWIN + checkpoint store (AD-5)
│   ├── learning_controller.py          # Shadow-only controller khuyến nghị review drift (AD-5)
│   ├── model_adaptation.py             # Đánh giá ứng viên model adaptation ở chế độ shadow (AD-5)
│   └── time_mode.py                    # Metadata chế độ thời gian P1.8
│
├── api/                                # Read-only HTTP adapters
│   ├── read_only_api.py                # API cổng 8001 (PostgreSQL + Bytewax shadow)
│   └── shadow_api.py                   # API cổng 8002 (chỉ đọc SQLite shadow)
│
├── frontend/                           # Giao diện React + Vite + TypeScript (read-only preview)
├── streaming/                          # Bytewax event-time flow, ledger, shadow store & reconciliation
├── migrations/                         # 001..010 SQL migrations theo phiên bản (kèm rollback cho 009/010)
├── grafana/                            # Datasource & dashboard provisioning cho Grafana
├── scripts/                            # Script audit, acceptance, replay, đối soát & staging
├── tests/                              # Bộ kiểm thử tự động pytest (unit/contract/acceptance)
├── p1_8_evidence/                      # Các artifact JSON tổng hợp phục vụ Shadow Analytics
└── docs/                               # Tài liệu kiến trúc, closure report, frontend spec & Git workflow
```

---

## 🚀 Hướng Dẫn Cài Đặt & Vận Hành

### 1. Khởi chạy cụm dịch vụ chính bằng Docker Compose

```bash
git clone https://github.com/MinhTran110/scc-anomaly-detection.git
cd scc-anomaly-detection

cp .env.example .env
docker compose up -d
```

Các cổng truy cập mặc định:
- **Streamlit NOC Dashboard:** `http://localhost:8501`
- **Read-Only API:** `http://127.0.0.1:8001/api/v1/health`
- **Grafana Dashboard:** `http://localhost:3000` (`admin` / `admin`)
- **PostgreSQL:** `localhost:5433` (`scc_calls`)
- **Redis:** `localhost:6380`

### 2. Chạy Streamlit Staging (PostgreSQL-only) & React Preview

```bash
# Streamlit staging đọc trực tiếp PostgreSQL ở cổng 8502 (không ảnh hưởng :8501)
bash scripts/run_streamlit_staging.sh

# React read-only preview ở cổng 5173 (proxy /api -> localhost:8001)
cd frontend
npm install
npm run dev
```

### 3. Chạy Bytewax Shadow Pipeline (Opt-in)

```bash
docker compose --profile p1_5 up -d bytewax bytewax_shadow_api
# Kiểm tra shadow observations tại http://127.0.0.1:8002/api/v1/shadow/observations
```

### 4. Chạy bộ kiểm thử tự động

```bash
python -m pytest -q
```

---

## 📚 Tài Liệu Tham Khảo Trong Kho Mã Nguồn

- Lộ trình chuẩn & ranh giới phạm vi: [docs/CANONICAL_ROADMAP.md](docs/CANONICAL_ROADMAP.md)
- Báo cáo thay đổi hệ thống: [SYSTEM_CHANGE_REPORT.md](SYSTEM_CHANGE_REPORT.md)
- Quyết định đóng P1.7 (Bytewax Shadow): [docs/P1_7_CLOSURE_DECISION.md](docs/P1_7_CLOSURE_DECISION.md)
- Ngữ nghĩa thời gian P1.8: [docs/P1_8_DATA_TIME_SEMANTICS_AUDIT.md](docs/P1_8_DATA_TIME_SEMANTICS_AUDIT.md)
- Thống nhất nguồn dữ liệu & cổng D1–D6: [docs/frontend/SOURCE_UNIFICATION_CLOSURE_REPORT.md](docs/frontend/SOURCE_UNIFICATION_CLOSURE_REPORT.md), [docs/frontend/D1_D6_GATE_REPORT.md](docs/frontend/D1_D6_GATE_REPORT.md)
- Đánh giá so sánh phát hiện bất thường & AD-5 shadow: [docs/ML_VS_HST_AUDIT.md](docs/ML_VS_HST_AUDIT.md), [docs/COMPARATIVE_DETECTION_EVALUATION.md](docs/COMPARATIVE_DETECTION_EVALUATION.md), [docs/AD5_MODEL_ADAPTATION_SHADOW.md](docs/AD5_MODEL_ADAPTATION_SHADOW.md)
- Quy trình làm việc với Git: [docs/GIT_WORKFLOW.md](docs/GIT_WORKFLOW.md)

---

## 👤 Tác Giả & Bản Quyền

- **Tác giả:** [MinhTran110](https://github.com/MinhTran110)
- **Dự án:** SCC Outbound Time-Series Pipeline & Real-Time Anomaly Detection
- **Giấy phép:** [MIT License](LICENSE)
