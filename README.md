# 📞 SCC Observability: Real-Time Outbound Time-Series Pipeline & Anomaly Detection Platform

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-v2%20Observability-009688.svg)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React%2018-TypeScript%20%2B%20ECharts-61DAFB.svg)](https://react.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20Alpine-336791.svg)](https://www.postgresql.org/)
[![Redis](https://img.shields.io/badge/Redis-7.2%20Streams-DC382D.svg)](https://redis.io/)
[![Docker](https://img.shields.io/badge/Docker-Compose%20v2-2496ED.svg)](https://www.docker.com/)
[![Tests](https://img.shields.io/badge/Pytest-190%20Passed-2EA44F.svg)](tests/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **Nền tảng Enterprise Observability, giám sát trực ban NOC, quản trị chiến dịch Outbound và phát hiện bất thường đa tầng cho trung tâm liên lạc SCC Contact Center — kết hợp SQL Aggregation chuẩn làm Official Baseline cùng tầng Shadow ML/Streaming (Early `1m/5m/15m`, `AD2_DYNAMIC`, `HST_RUNTIME_SHADOW`, `ADWIN`).**

---

## 🔒 Nguyên Tắc Vận Hành Cốt Lõi (Operational Guardrails)

Hệ thống tuân thủ nghiêm ngặt kiến trúc **Official Baseline + Shadow-Only AI**:

1. **PostgreSQL SQL Aggregation là nguồn chuẩn duy nhất (Official Baseline):** `public.calls`, `public.calls_stream`, `public.call_timeseries` (khung 15 phút) và `public.call_timeseries_error_detail` là nguồn dữ liệu đối soát chính thức.
2. **ML & Early Warning chạy hoàn toàn ở chế độ `SHADOW_ONLY`:** `HST_RUNTIME_SHADOW`, `AD2_DYNAMIC`, `ADWIN_DRIFT`, `LEARNING_CONTROLLER` và Early Warning `1m/5m/15m` ghi nhận vào bảng shadow (`007..010`) để kiểm chứng độc lập, **không** ghi đè cảnh báo chính thức.
3. **Không tự động gửi cảnh báo Production / Telegram:** Mọi tác vụ đánh giá/xác nhận sự cố đi qua quy trình duyệt của trực ban NOC (Human-in-the-Loop).
4. **Minh bạch nguồn dữ liệu:** Tách bạch rõ trên UI giữa kết quả đánh giá trên dữ liệu thực tế (NOC ground-truth reviews) với các chỉ số kiểm thử offline/synthetic; không giả lập số liệu dịch vụ.

---

## 🏗️ Kiến Trúc Tổng Thể (Enterprise Stack v2)

```mermaid
flowchart TB
    subgraph L1["1. INGESTION & SINGLE-WRITER CANONICAL PIPELINE"]
        P["producer.py\n(PRODUCER_MODE=redis_only\nSinh CDR đa kịch bản)"]
        R["Redis Stream :6380\nscc_call_stream (MAXLEN 100k)\n+ DLQ: scc_call_stream:dlq"]
        W["stream_consumer_worker.py\n(Sole PostgreSQL Writer,\n15m Rebuild, Target Reconcile,\nShadow 1m/5m/15m + AD2 + HST)"]
        PG[("PostgreSQL 16 :5433\n25 bảng canonical · Migrations 001..011\ncalls, calls_stream, raw_cdr, call_events,\ncall_timeseries, call_timeseries_error_detail,\ncall_timeseries_campaign, campaigns,\ncampaign_targets, incident_episode_state")]

        P -->|"XADD (cdr_contract)"| R
        R -->|"XREADGROUP / XAUTOCLAIM / XACK"| W
        W -->|"Canonical Writes + Incremental 15m"| PG
    end

    subgraph L2["2. LIVE SHADOW INTELLIGENCE (SHADOW_ONLY)"]
        SH["early_detection_shadow.py\n• Event-Time 1m/5m/15m Early Warning\n• Leak-Free Prequential AD2_DYNAMIC\n• Prequential HST_RUNTIME_SHADOW\n• ADWIN Drift & Learning Controller"]
        PGSH[("Canonical Shadow Tables (007..010)\ndetection_shadow_state\ndetection_shadow_alerts\ndetection_latency_samples\ndetection_ground_truth_reviews\nmodel_adaptation_state\nadwin_drift_checkpoints")]

        W --> SH --> PGSH
    end

    subgraph L3["3. ENTERPRISE API, RBAC & OBSERVABILITY UI"]
        API["FastAPI v2 :8001\napi/fastapi_app.py\n• Incident Episode Grouper\n• RBAC API-Key Guard (auth_guard.py)\n• SCC_ENV=staging|production Gate"]
        NGX["Nginx Reverse Proxy :5173\n(Dynamic Docker DNS resolver\n127.0.0.11 valid=10s)"]
        FE["React 18 + TypeScript + ECharts\n11-Module Enterprise SPA\n(Datadog / Grafana / Kibana / Sentry UX)"]

        PG --> API
        PGSH --> API
        R -.->|"Lag / Pending / DLQ Telemetry"| API
        API --> NGX --> FE
    end

    subgraph L4["4. OPTIONAL / LEGACY PROFILES"]
        GF["Grafana :3000\n(SQL Observability)"]
        ST["Streamlit Legacy :8501\n(--profile legacy_ui)"]
        BW["Bytewax Shadow :8002\n(--profile p1_5)"]

        PG -.-> GF
        PG -.-> ST
        R -.-> BW
    end
```

---

## 🖥️ 11 Module Giao Diện Enterprise Observability (`frontend/`)

Giao diện xây dựng theo chuẩn vận hành doanh nghiệp (tổng hợp cấu trúc từ **Datadog**, phân tích đa chiều từ **Grafana**, truy vết log từ **Kibana Discover** và điều tra sự cố từ **Sentry**), dùng chung **Global Filter Bar** (`Time Range`, `Custom Date/Time`, `Carrier`, `Error Code`, `Detector`, `Status`, `Data Quality`, `Saved Views`, `Auto-Refresh`, `UTC`):

| # | Module | Chức năng cốt lõi đã vận hành thực tế |
| :---: | :--- | :--- |
| **01** | **Overview** | KPI tổng quan (`Total Calls`, `Answered Calls`, `Technical Failure Rate`, `Connection Rate`, `Active Anomalies`, `Data Freshness`) bấm drill-down trực tiếp; biểu đồ `Call Volume & Technical Failure Rate Trend` toàn chiều rộng (`span-12`); Carrier Performance & Recent Anomalies. |
| **02** | **Carriers** | Xếp hạng và so sánh hiệu suất nhà mạng (`Viettel`, `Vinaphone`, `Mobifone`), tỷ lệ lỗi kỹ thuật SIP, phân bổ mã lỗi và lịch sử xu hướng khi chọn từng nhà mạng. |
| **03** | **Analytics (DA Workbench)** | Bộ công cụ phân tích nghiệp vụ: đồng bộ bộ lọc `campaign_id` toàn trang, chuyển độ phân giải `15m / Hourly / Daily`, `Short-Call Ratio (≤10s)` kèm `P50/P90/P95`, bảng **Golden Hours Performance Matrix** toàn chiều rộng, Heatmap `Day-of-Week × Hour`, Histogram thời lượng, `Business Dispositions`, `Multi-Carrier Benchmark`, `Agent Leaderboard`, so sánh kỳ trước (`N/A` trung tính khi thiếu dữ liệu kỳ trước) và **Export CSV**. |
| **04** | **Campaigns** | Quản trị CRUD chiến dịch (`public.campaigns`), gán & tự động đối soát tiến độ khách hàng mục tiêu (`public.campaign_targets` ↔ `public.calls`), nút `Start / Pause / Resume` + `Edit`, xem chuỗi thời gian `call_timeseries_campaign`, phân bổ disposition và danh sách cuộc gọi liên kết (`calls × customers × employees × call_results`). |
| **05** | **Anomalies** | Danh sách từng bucket bất thường (`P1_4_STATIC`, `AD2_DYNAMIC`, `HST_RUNTIME_SHADOW`), tách rõ Official Baseline vs Shadow ML, duyệt từng bản ghi và liên kết thẳng sang CDR gốc tại `06. Logs & Traces`. |
| **06** | **Logs & Traces** | Trung tâm truy vấn CDR & Event theo phong cách Kibana/Datadog: tìm theo `Call ID`, `Event ID`, `Carrier`, `Error Code`, `Timestamp`, lọc theo trạng thái xử lý & provenance, mở Detail Drawer xem Raw CDR JSON, timeline xử lý và anomaly liên quan. |
| **07** | **Incidents** | Quản lý **Incident Episodes** được gom tất định từ các bucket bất thường liền kề (`64` raw anomalies → `21` episodes, giảm ~67% nhiễu cảnh báo), hỗ trợ đầy đủ vòng đời **`OPEN → ACKNOWLEDGED → RESOLVED`**, ghi chú điều tra và đồng bộ duyệt hàng loạt sang toàn bộ bucket thành viên. Sidebar tách riêng badge `05. Anomalies` và `07. Incidents`. |
| **08** | **ML & Drift** | Giám sát trực tiếp các detector (`P1_4_STATIC`, `AD2_DYNAMIC`, `ML_IF_ONLY`, `ML_ENGINE_FULL`, `HST_RUNTIME_SHADOW`, `ADWIN_DRIFT`, `LEARNING_CONTROLLER`), luồng **Early Warning `1m/5m/15m`**, tín hiệu drift, độ trễ phát hiện (`detection_latency_samples`) và **Live NOC Reviewed Precision** tính từ nhãn duyệt thật của trực ban. |
| **09** | **Data Quality** | Đối soát Raw CDR ↔ Event ↔ 15m Aggregate Mart (`MATCH / MISMATCH`), theo dõi bản ghi thiếu/trùng/trễ, provenance coverage, **Redis DLQ (`scc_call_stream:dlq`)** và hàng đợi tự phục hồi **`aggregate_rebuild_queue`** trực tiếp. |
| **10** | **System Health** | Giám sát thực tế các thành phần (`PostgreSQL`, `Redis`, `FastAPI v2`, `Stream Worker`, `Producer`, `Frontend`): CPU, RAM (`psutil`), DB latency, Redis consumer lag/pending, heartbeat và error logs. |
| **11** | **Settings** | Cài đặt giao diện (`Dark/Light`, múi giờ, chu kỳ auto-refresh, saved filter views) và mục **Operator RBAC Session (Production Auth)** để nhập khóa `X-SCC-API-Key` / `X-SCC-Role` (lưu an toàn trong `sessionStorage`, tự xóa khi đóng tab). |

---

## 📈 Lộ Trình & Các Đợt Cải Tiến Đã Hoàn Thành

| Giai đoạn | Phạm vi chính | Trạng thái |
| :--- | :--- | :--- |
| **P1.1 – P1.4 (Foundation & Baseline)** | Hợp đồng CDR (`cdr_contract.py`), chuẩn hóa kết quả cuộc gọi (`result_mapping.py`, `canonical_metrics.py`), dual-write & incremental aggregation (`db_writer.py`), bảng `call_timeseries_error_detail`, phát hiện Wilson 95% + Z-score 2.5σ + schema `007`/`008`. | **Official / Active** |
| **P1.5 – P1.8 & DDE-1..4** | Bytewax streaming shadow (`1m/5m/15m`), ngữ nghĩa thời gian (`time_mode.py`), sinh dữ liệu đa kịch bản tất định (`mock_cdr_scenarios.py`), phân tích thời lượng & Golden Hour theo dữ liệu thực tế (`duration_analytics.py`). | **Completed / Shadow** |
| **WS4 & AD-1..AD-5 (Adaptive ML)** | Temporal Baseline theo khung giờ/ngày (`temporal_baseline.py`), ma trận đánh giá (`ad3_evaluation.py`), so sánh 5 nhánh detector (`comparative_evaluation.py`), ADWIN drift (`adwin_drift.py`), Learning Controller (`learning_controller.py`) và Model Adaptation (`model_adaptation.py`). | **Shadow-Only** |
| **v2 Enterprise UI & Worker Pipeline** | Di chuyển sang **FastAPI v2 + React 18/TS/ECharts + Nginx**, bổ sung `stream_consumer_worker.py` (drain Redis + DLQ + rebuild queue + mirror `007..010`), sửa precedence biến môi trường Docker, migration `011_cleanup_duplicate_fks.sql`, xây dựng DA Workbench (`03. Analytics`) & quản lý chiến dịch (`04. Campaigns`) kèm đối soát targets tự động. | **Completed & Deployed** |
| **Go-Live Đợt 1 (`b82fdc6`)** | Kích hoạt trực tiếp `early_detection_shadow.py` (`1m/5m/15m` Early Warning + leak-free prequential `AD2_DYNAMIC` + prequential `HST_RUNTIME_SHADOW` ghi vào bảng `008`), Live NOC Precision trên `08. ML & Drift`, Live Redis DLQ & Rebuild Queue trên `09. Data Quality`, đồng bộ `campaign_id` toàn trang `03. Analytics`. | **Completed & Verified** |
| **Go-Live Đợt 2 (`9bdfb87`)** | Xây dựng `incident_episodes.py` gom bất thường liền kề thành Incident Episodes (`-67%` alert fatigue), vòng đời `OPEN → ACKNOWLEDGED → RESOLVED` lưu bền vững (`incident_episode_state`), bulk review propagation, tách badge Sidebar và thêm dynamic DNS resolver `127.0.0.11` cho Nginx. | **Completed & Verified** |
| **Go-Live Đợt 3 (`ae9bb50`)** | **Production Hardening:** chế độ single-writer `PRODUCER_MODE=redis_only`, khóa simulator bằng `SCC_ENV=production` (`HTTP 403` + tự ẩn nút `Ingest Test Batch`), phân quyền ghi RBAC API-Key (`api/auth_guard.py`, `SCC_AUTH_REQUIRED=true`) với 4 vai trò (`NOC_OPERATOR`, `CAMPAIGN_MANAGER`, `ML_ADMIN`, `ADMIN`) và UI `Operator RBAC Session` trên `11. Settings`. | **Completed & Verified** |

---

## 🛡️ Bảo Mật & Chuyển Đổi Staging → Production (Đợt 3)

### 1. Phân quyền RBAC trên các endpoint ghi (`api/auth_guard.py`)

| Vai trò (`X-SCC-Role`) | Biến môi trường API Key | Quyền thao tác ghi được cấp |
| :--- | :--- | :--- |
| `NOC_OPERATOR` | `SCC_API_KEY_NOC` | Duyệt anomaly, chuyển trạng thái Incident (`OPEN / ACKNOWLEDGED / RESOLVED`), bulk review. |
| `CAMPAIGN_MANAGER` | `SCC_API_KEY_CAMPAIGN` | Tạo/cập nhật chiến dịch, gán targets, chạy đối soát `reconcile-targets`. |
| `ML_ADMIN` | `SCC_API_KEY_ML` | Chạy tác vụ kiểm thử/điều hành shadow ML & rebuild queue. |
| `ADMIN` | `SCC_API_KEY_ADMIN` | Toàn quyền mọi endpoint ghi. |

- Khi `SCC_AUTH_REQUIRED=false` (mặc định ở Staging): cho phép thao tác kiểm thử mà không cần key; `TopHeader` hiển thị nhãn `STAGING`.
- Khi `SCC_AUTH_REQUIRED=true`: mọi request ghi thiếu/sai `X-SCC-API-Key` trả `401 Unauthorized`, sai vai trò trả `403 Forbidden`; `TopHeader` hiển thị nhãn `RBAC ON`.
- Khi `SCC_ENV=production`: `POST /api/v1/pipeline/simulate` luôn trả `403 Forbidden` và nút `Ingest Test Batch` bị ẩn hoàn toàn khỏi giao diện.

### 2. Chế độ Ingestion Single-Writer (`PRODUCER_MODE`)

- **`PRODUCER_MODE=redis_only` (mặc định trên Docker Compose v2):** `producer.py` chỉ đẩy CDR vào Redis Stream (`scc_call_stream`); `scc_worker` là **sole canonical writer** ghi PostgreSQL, tái dựng bucket 15m, đối soát targets và chạy shadow detection — loại bỏ double-write và giảm ~50% tải ghi DB.
- **`PRODUCER_MODE=dual_legacy`:** giữ hành vi cũ (producer ghi song song Redis + PostgreSQL) khi cần chạy độc lập không có worker.

---

## 🗄️ Cơ Sở Dữ Liệu & Migrations (`001..011`)

PostgreSQL 16 (`scc_calls`) lưu trữ **25 bảng canonical** chia làm 4 nhóm:

- **Nghiệp vụ & Chiến dịch:** `customers`, `employees`, `campaigns`, `campaign_targets`, `call_results`, `calls`.
- **Chuỗi thời gian chính thức (Official Baseline):** `calls_stream`, `raw_cdr`, `call_events`, `call_timeseries` (lưới 15 phút + zero-imputation), `call_timeseries_error_detail` (theo nhà mạng & 5 mã lỗi kỹ thuật SIP chuẩn: `503_CONGESTION`, `500_SERVER_ERROR`, `504_GATEWAY_TIMEOUT`, `429_TOO_MANY_REQUESTS`, `408_REQUEST_TIMEOUT`), `call_timeseries_campaign`, `aggregate_rebuild_queue`.
- **Quản trị Sự cố & Phản hồi Trực ban:** `incident_episode_state`, `detection_ground_truth_reviews`, `incidents`.
- **Tầng Shadow ML & Drift (`SHADOW_ONLY`):** `detection_shadow_state`, `detection_shadow_alerts`, `detection_latency_samples`, `model_adaptation_state`, `adwin_drift_checkpoints`.

Danh sách migrations theo phiên bản trong `migrations/`:
- `001_add_incidents.sql` — Bảng sự cố cơ bản.
- `002_consistency_and_recovery.sql` & `003_calls_bigint_dependency_safe.sql` — Chuẩn hóa `calls.call_id` sang `BIGINT` và ràng buộc toàn vẹn.
- `004_add_timeseries_error_detail.sql` — Bảng chi tiết lỗi theo `(bucket_time, carrier, error_code)`.
- `005_aggregate_rebuild_control.sql` — `schema_migrations` và `aggregate_rebuild_queue`.
- `006_add_campaign_aggregation.sql` — `calls_stream.campaign_id` và `call_timeseries_campaign`.
- `007_ground_truth_review.sql` — Bảng duyệt ground-truth của NOC (`detection_ground_truth_reviews`).
- `008_shadow_state_alert_latency.sql` — `detection_shadow_state`, `detection_shadow_alerts`, `detection_latency_samples`.
- `009_add_model_adaptation_state.sql` & `010_add_adwin_checkpoints.sql` *(kèm `_down.sql`)* — Trạng thái shadow model adaptation và checkpoint ADWIN.
- `011_cleanup_duplicate_fks.sql` — Dọn dẹp khóa ngoại trùng lặp trong quá trình init/migrate lặp lại.

---

## 📁 Cấu Trúc Thư Mục Dự Án

```text
scc-anomaly-detection/
├── docker-compose.yml                      # Stack v2: PostgreSQL 16, Redis 7.2, db_init, fastapi_v2, worker, producer, frontend (Nginx), grafana + profiles (legacy_ui, p1_5)
├── Dockerfile                              # Image Python 3.11 cho FastAPI v2 / Worker / Producer
├── Dockerfile.bytewax                      # Image riêng cho Bytewax 0.21.1 shadow pipeline
├── requirements.txt                        # Thư viện Python khóa phiên bản (FastAPI, scikit-learn 1.4.1.post1, psutil, psycopg2, redis...)
├── timeseries.sql                          # Schema PostgreSQL + seed data + hàm tổng hợp/đối soát
├── shared_dashboard_queries.py             # Tập truy vấn SQL chuẩn dùng chung cho API & Dashboard
│
├── api/                                    # Backend API & Security Guard
│   ├── fastapi_app.py                      # FastAPI v2 (:8001) phục vụ toàn bộ 11 module UI, Campaign CRUD, Incident lifecycle, Shadow & Telemetry
│   ├── auth_guard.py                       # Production env gate (SCC_ENV) & Role-Based API-Key Guard (SCC_AUTH_REQUIRED)
│   ├── read_only_api.py                    # Read-only HTTP adapter (legacy/compat)
│   └── shadow_api.py                       # Shadow SQLite API (:8002, profile p1_5)
│
├── anomaly_detection_python/               # Core Pipeline, Worker, Detection & Shadow ML
│   ├── producer.py                         # Bộ sinh CDR (PRODUCER_MODE=redis_only|dual_legacy)
│   ├── stream_consumer_worker.py           # Sole canonical DB writer: drain Redis + DLQ + rebuild 15m + reconcile targets + shadow loop
│   ├── early_detection_shadow.py           # Live 1m/5m/15m Event-Time Early Warning + leak-free AD2_DYNAMIC + prequential HST_RUNTIME_SHADOW
│   ├── incident_episodes.py                # Deterministic Incident Episode Grouper + OPEN/ACK/RESOLVED lifecycle
│   ├── mock_cdr_scenarios.py               # Bộ sinh kịch bản CDR tất định (đa profile & seed)
│   ├── cdr_contract.py / result_mapping.py / canonical_metrics.py
│   ├── stream_engine.py                    # Redis Stream client (MAXLEN 100k, XREADGROUP, XAUTOCLAIM, DLQ)
│   ├── db_writer.py                        # Canonical PostgreSQL writes, incremental 15m aggregation & reconciliation
│   ├── daily_reporter.py                   # Official baseline Wilson 95% + Z-score 2.5σ + báo cáo cuối ngày
│   ├── temporal_baseline.py                # AD-2 Temporal Baseline (giờ-trong-ngày × thứ-trong-tuần)
│   ├── duration_analytics.py               # Phân tích thời lượng, Short-Call Ratio & Golden Hours
│   ├── adwin_drift.py / learning_controller.py / model_adaptation.py
│   ├── entity_detection.py / p1_4_hardening.py / p1_4_hardening_repository.py
│   └── ml_baseline_trainer.py / ml_train_pipeline.py / ml_inference_engine.py
│
├── frontend/                               # React 18 + Vite + TypeScript + Apache ECharts + Nginx
│   ├── Dockerfile                          # Multi-stage build (Node 20 -> Nginx Alpine)
│   ├── nginx.conf                          # SPA routing + /api proxy với dynamic Docker DNS (127.0.0.11 valid=10s)
│   └── src/
│       ├── api.ts / types.ts               # API client tự gắn X-SCC-API-Key & X-SCC-Role từ sessionStorage
│       ├── components/                     # Sidebar, TopHeader (STAGING/PRODUCTION + RBAC ON), GlobalFilterBar, ECharts wrappers
│       └── pages/                          # 11 pages: Overview, Carriers, Analytics, Campaigns, Anomalies, LogsExplorer, Incidents, MLDrift, DataQuality, SystemHealth, Settings
│
├── migrations/                             # 001..011 SQL migrations theo phiên bản
├── streaming/                              # Bytewax event-time shadow flow (opt-in profile p1_5)
├── grafana/                                # Datasource & dashboard provisioning cho Grafana
├── scripts/                                # Script khởi tạo DB (init_and_verify_pg.py), audit, replay & đối soát
├── tests/                                  # Bộ kiểm thử tự động pytest (190 test cases pass)
└── docs/                                   # Tài liệu kiến trúc, closure reports & Git workflow
```

---

## 🚀 Hướng Dẫn Cài Đặt & Vận Hành

### 1. Chạy cụm Enterprise Stack v2 (Staging mặc định)

```bash
git clone -b feat/fastapi-react-v2 https://github.com/MinhTran110/scc-anomaly-detection.git
cd scc-anomaly-detection

cp .env.example .env
# Khởi chạy hạ tầng + API v2 + Worker + React Frontend (chưa bật producer tự động)
docker compose up -d db redis db_init fastapi_v2 worker frontend
```

Các điểm truy cập mặc định:
- **SCC Enterprise Observability UI (React + Nginx):** `http://localhost:5173`
- **FastAPI v2 Health & OpenAPI Docs:** `http://localhost:8001/api/v1/health` · `http://localhost:8001/docs`
- **PostgreSQL 16:** `localhost:5433` (`scc_calls`)
- **Redis 7.2:** `localhost:6380`
- **Grafana (tùy chọn):** `docker compose up -d grafana` → `http://localhost:3000` (`admin` / `admin`)

Để chạy hoặc tạm dừng luồng sinh CDR giả lập (`PRODUCER_MODE=redis_only`):

```bash
docker compose up -d producer    # Bắt đầu đẩy CDR vào Redis Stream
docker compose stop producer     # Tạm dừng producer (worker & UI vẫn hoạt động bình thường)
```

### 2. Chuyển sang chế độ Production (Khóa Simulator + Bật RBAC)

**Linux / macOS (Bash):**
```bash
export SCC_ENV=production
export SCC_AUTH_REQUIRED=true
export PRODUCER_MODE=redis_only
export SCC_API_KEY_NOC="replace-with-noc-secret"
export SCC_API_KEY_CAMPAIGN="replace-with-campaign-secret"
export SCC_API_KEY_ML="replace-with-ml-secret"
export SCC_API_KEY_ADMIN="replace-with-admin-secret"
docker compose up -d --build fastapi_v2 worker frontend
```

**Windows (PowerShell):**
```powershell
$env:SCC_ENV = "production"
$env:SCC_AUTH_REQUIRED = "true"
$env:PRODUCER_MODE = "redis_only"
$env:SCC_API_KEY_NOC = "replace-with-noc-secret"
$env:SCC_API_KEY_CAMPAIGN = "replace-with-campaign-secret"
$env:SCC_API_KEY_ML = "replace-with-ml-secret"
$env:SCC_API_KEY_ADMIN = "replace-with-admin-secret"
docker compose up -d --build fastapi_v2 worker frontend
```

> Sau khi bật `SCC_AUTH_REQUIRED=true`, mở **`11. Settings → Operator RBAC Session (Production Auth)`** trên trình duyệt, chọn vai trò tương ứng và nhập API key để thực hiện các thao tác duyệt sự cố hoặc quản lý chiến dịch.

### 3. Các Profile mở rộng (Opt-in)

```bash
# Bytewax Shadow Pipeline (cổng 8002)
docker compose --profile p1_5 up -d bytewax bytewax_shadow_api

# Giao diện Streamlit Legacy (cổng 8501)
docker compose --profile legacy_ui up -d dashboard
```

### 4. Chạy bộ kiểm thử tự động & build Frontend

```bash
# Chạy toàn bộ test suite (190 passed)
python -m pytest -q

# Kiểm tra TypeScript & production bundle cho Frontend
cd frontend
npm install
npm run build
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
- **Dự án:** SCC Outbound Time-Series Pipeline & Enterprise Anomaly Detection Platform
- **Giấy phép:** [MIT License](LICENSE)
