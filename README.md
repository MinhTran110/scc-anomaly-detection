# 📞 SCC Call Monitor: Real-Time Outbound Observability, Anomaly Detection & GraphRAG AI Platform

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-v2%20Observability-009688.svg)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React%2018-TypeScript%20%2B%20ECharts-61DAFB.svg)](https://react.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20Alpine-336791.svg)](https://www.postgresql.org/)
[![Redis](https://img.shields.io/badge/Redis-7.2%20Streams-DC382D.svg)](https://redis.io/)
[![Neo4j](https://img.shields.io/badge/Neo4j-5.26%20GraphRAG-018BFF.svg)](https://neo4j.com/)
[![Docker](https://img.shields.io/badge/Docker-Compose%20v2-2496ED.svg)](https://www.docker.com/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **Nền tảng Enterprise Observability (`SCC CALL MONITOR · OUTBOUND ANOMALY OPS`) cho trung tâm liên lạc SCC Contact Center — kết hợp PostgreSQL SQL Aggregation làm Official Baseline, tầng Shadow ML/Streaming (`1m/5m/15m`, `AD2_DYNAMIC`, `HST_RUNTIME_SHADOW`, `ADWIN`, `Learning Controller`), phân tích Root-Cause đa tầng tới `call_id` gốc và trợ lý điều tra sự cố Read-Only GraphRAG AI Assistant (Live SQL + Neo4j 5.26 + Hot-Reload Corpus).**

---

## 🔒 Nguyên Tắc Vận Hành Cốt Lõi (Operational Guardrails)

1. **PostgreSQL SQL Aggregation là nguồn chuẩn duy nhất (Official Baseline):** `public.calls`, `public.calls_stream`, `public.call_timeseries` (khung 15 phút), `public.call_timeseries_error_detail` và `public.call_timeseries_campaign` là nguồn đối soát chính thức.
2. **ML & Early Warning chạy hoàn toàn ở chế độ `SHADOW_ONLY`:** `EARLY_1M_5M_SHADOW`, `AD2_DYNAMIC`, `HST_RUNTIME_SHADOW`, `ADWIN_DRIFT` và `LEARNING_CONTROLLER` ghi nhận vào bảng shadow (`007..010`) để kiểm chứng độc lập, **không** tự phát cảnh báo production.
3. **Human-in-the-Loop & Không tự gửi Telegram:** Mọi duyệt nhãn sự cố (`Confirmed` / `Not an Issue` / `Needs Check`) và phê duyệt nâng phiên bản baseline (`Promote` / `Rollback`) đều do người vận hành quyết định.
4. **AI Assistant tuyệt đối Read-Only & Retrieval-First:** Trợ lý AI truy xuất đồng thời Live SQL (FastAPI v2), Neo4j Knowledge Graph và Approved Docs; trích dẫn bằng chứng cụ thể tới `call_id`, không bịa số liệu và không sửa dữ liệu vận hành.

---

## 🏗️ Kiến Trúc Tổng Thể (Enterprise Stack v2.5)

```mermaid
flowchart TB
    subgraph L1["1. INGESTION & SINGLE-WRITER CANONICAL PIPELINE"]
        P["scc_producer\n(PRODUCER_MODE=redis_only\nSinh CDR đa kịch bản)"]
        R["scc_redis :6380\nscc_call_stream MAXLEN 100k\n+ DLQ: scc_call_stream:dlq"]
        W["scc_worker\n(Sole Canonical PG Writer\n15m Rebuild + Top Error Carrier\n+ Target Reconcile + Shadow Loop)"]
        PG[("scc_postgres :5433\nPostgreSQL 16 · 25 bảng canonical\nMigrations 001..011")]

        P -->|"XADD cdr_contract"| R
        R -->|"XREADGROUP / XAUTOCLAIM / XACK"| W
        W -->|"Canonical Writes & 15m Marts"| PG
    end

    subgraph L2["2. SHADOW INTELLIGENCE & GOVERNANCE (SHADOW_ONLY)"]
        SH["early_detection_shadow.py\n• Fast SIP Burst 1m & Sustained 5m\n• Prequential AD2_DYNAMIC per Hour/Carrier\n• Prequential HST_RUNTIME_SHADOW 4D"]
        LC["adwin_drift.py + learning_controller.py\n• Time-Slot ADWIN 08:00-17:00\n• Call-Outcome Health Guardrails\n• Versioned Baseline Promote / Rollback"]

        W --> SH --> PG
        PG --> LC --> PG
    end

    subgraph L3["3. API, ROOT-CAUSE ENGINE & REACT OBSERVABILITY UI"]
        API["scc_fastapi_v2 :8001\napi/fastapi_app.py\n• Root-Cause Isolation root_cause.py\n• Incident Episode Grouper\n• Single-Bucket & Episode Reviews\n• RBAC Guard & SCC_ENV Gate"]
        NGX["scc_frontend Nginx :5173\nDynamic DNS 127.0.0.11\n/api -> fastapi_v2\n/api/chatbot -> chatbot_backend"]
        FE["React 18 + TypeScript + ECharts\n11-Module Enterprise SPA\n+ AI Assistant Side Panel"]

        PG --> API
        R -.->|"Lag / Pending / DLQ"| API
        API --> NGX --> FE
    end

    subgraph L4["4. READ-ONLY GRAPHRAG AI ASSISTANT"]
        NEO[("scc_neo4j :7474 / :7687\nNeo4j 5.26 Community\n28 Entities · 39 Relationships\nAuto-synced Campaigns & Carriers")]
        BOT["scc_chatbot_backend :8010\n• Live SQL Metrics + Root Cause\n• MCP Knowledge Store Hot-Reload\n• Auto-Watch Docs every 180s\n• OpenRouter meta/muse-ember-1.1"]

        API -->|"Read-Only Live SQL"| BOT
        NEO <-->|"Bolt GraphRAG"| BOT
        BOT --> NGX
    end
```

---

## 🖥️ 11 Module Giao Diện Enterprise (`frontend/`)

Tất cả các trang dùng chung **Global Filter Bar** (`Time Range`, `Custom UTC Range`, `Carrier`, `Error Code`, `Detector`, `Status`, `Quality`, `Save/Load View`, `Auto-Refresh`) và **TopHeader** (`API Connected`, `STAGING/PRODUCTION`, `Reconcile: MATCH / SYNCING / MISMATCH`, `UTC`, `Ask AI`, `Dark/Light`):

| # | Module | Chức năng cốt lõi đã vận hành thực tế |
| :---: | :--- | :--- |
| **01** | **Overview** | 6 thẻ KPI tổng quan bấm drill-down trực tiếp; biểu đồ `Call Volume & Technical Failure Rate Trend` toàn chiều rộng kèm tooltip chi tiết số lỗi SIP, P2 upper limit và top carrier/error; Carrier Performance & Recent Anomalies. |
| **02** | **Carriers** | Xếp hạng và đối chiếu 3 nhà mạng (`VIETTEL`, `VNPT`, `MOBIFONE`), lỗi kỹ thuật SIP, phân bổ mã lỗi và lịch sử chi tiết từng nhà mạng. |
| **03** | **Analytics** | Trung tâm phân tích nghiệp vụ: đồng bộ lọc `campaign_id`, độ phân giải `15m / Hourly / Daily`, `Short Calls (≤10s)` kèm `Median / 90%` (P50/P90/P95 trong tooltip), **Golden Hours Performance Matrix** (công thức `Golden Score` minh bạch), Heatmap `Day × Hour`, Histogram, Dispositions, Multi-Carrier Benchmark, Agent Leaderboard và **Export CSV**. |
| **04** | **Campaigns** | CRUD chiến dịch (`public.campaigns`), quản lý 3 chiến dịch tiếng Việt cùng 3 Campaign Manager chuyên trách, gán & tự động đối soát `campaign_targets` ↔ `calls`, nút `Start / Pause / Resume` + `Edit`, chuỗi thời gian `call_timeseries_campaign`, bảng `Call Dispositions` và danh sách cuộc gọi liên kết. |
| **05** | **Anomalies** | Tách rõ **Official Rule (15m)** vs **Early & AI Signals** (`Fast SIP Burst 1m`, `Sustained Burst 5m`, `Adaptive Baseline AD2`, `AI Pattern HST`); Drawer chi tiết có **15m Summary**, **Root-Cause Trace** (tầng lỗi + tỷ trọng % + Top Agents + **Sample Evidence CDRs** bấm nhảy sang `call_id`), **Quick Review** đơn khung (`Confirm Issue` / `Not an Issue` / `Needs Check`, đồng bộ logic với Episode cha) và **Investigate with AI**. |
| **06** | **Logs & Traces** | Truy vấn CDR chuẩn Kibana/Datadog: tìm theo `Call ID`, `Event ID`, `Carrier`, `Error Code`, `Timestamp`, lọc theo trạng thái xử lý & chất lượng; Detail Drawer xem Raw CDR JSON, processing timeline và anomaly liên quan. |
| **07** | **Incidents** | Gom tất định các bất thường liền kề (`≤ 30 phút`, cùng chữ ký gốc) thành **Incident Episodes** (`-67%` nhiễu cảnh báo), vòng đời **`OPEN → ACKNOWLEDGED → RESOLVED`** (`incident_episode_state`), khối **Root-Cause Trace** + Sample CDRs, duyệt hàng loạt toàn đợt và **Investigate with AI**. |
| **08** | **ML & Drift** | Thiết kế 3 sub-tab chuẩn MLOps: **(1) Drift & Adaptation** (biểu đồ ECharts `Hourly Baseline vs Observed Traffic & Shadow Proposal`, thẻ `Before → After` kèm Holdout `F1` & `False Alarms/Day`, ma trận Guardrail kèm lý do chặn/duyệt), **(2) Detectors & Shadow** (biểu đồ so sánh sản lượng + danh bạ 8 detector + nút `Run Shadow Scan`), **(3) Versions & Rollback** (nút `Inspect Thresholds` 10 khung giờ, `Promote` & `Rollback`). |
| **09** | **Data Quality** | Đối soát Raw CDR ↔ 15m Aggregate (`MATCH` / `SYNCING` / `MISMATCH` cho khung lịch sử đã đóng), đếm thiếu/trùng/trễ, provenance coverage, **Redis DLQ (`scc_call_stream:dlq`)** và hàng đợi `aggregate_rebuild_queue`. |
| **10** | **System Health** | Giám sát thực tế `PostgreSQL`, `Redis`, `FastAPI v2`, `Stream Worker`, `Producer`, `Frontend` (CPU, RAM qua `psutil`, DB latency, Redis consumer lag/pending, heartbeat). |
| **11** | **Settings** | Cài đặt theme (`Dark/Light`), múi giờ, chu kỳ auto-refresh, quản lý `Saved Views` và **Operator RBAC Session** (`X-SCC-API-Key` / `X-SCC-Role` lưu trong `sessionStorage`). |

---

## 🤖 Trợ Lý AI Điều Tra Sự Cố (Read-Only GraphRAG)

Tích hợp sẵn từ repo [scc-chatbot](https://github.com/MinhTran110/scc-chatbot) (nhánh `feat/scc-observability-integration`) ngay trong side panel **Ask AI** và các nút **Investigate with AI** / **Ask AI Advisor**:

- **3 nguồn bằng chứng minh bạch (hiển thị trong drawer `Sources` gọn gàng):**
  1. **Live SQL (`scc_live_api`)**: Gọi trực tiếp FastAPI v2 theo ngữ cảnh màn hình và `#incident_id` cụ thể (`/anomalies/{id}/context`, `/incidents/{id}`, `/operations/summary`, `/carriers`, `/errors`, `/ml/detectors`, `/campaigns`, `/data-quality`), kèm `root_cause`, `employees` và `sample_cdrs` (`call_id`).
  2. **Neo4j 5.26 Knowledge Graph (Bolt cục bộ `:7687`)**: `28` thực thể (5 mã lỗi SIP, 3 loại bất thường phi-SIP `TRAFFIC_SPIKE`/`DROP_TRAFFIC`/`QUALITY_DEGRADATION`, 3+ nhà mạng, 3+ chiến dịch, 6 service, 3 bảng chuẩn, 4 SOP Runbook) và `39` quan hệ ngữ nghĩa.
  3. **Approved Local Knowledge Store (`.data/knowledge.json`)**: Tự động nạp tài liệu từ `README.md`, `SYSTEM_CHANGE_REPORT.md`, `docs/` (hiện ~`85` docs / `402` chunks).
- **Tự động cập nhật không cần restart:**
  - MCP server tự `reload_if_changed()` theo `mtime` của `knowledge.json` (ghi nguyên tử qua `os.replace`).
  - Auto-Watch nền mỗi **180 giây** (`KNOWLEDGE_AUTO_SYNC_SECONDS`) kiểm tra thay đổi `.md` và danh mục Campaign/Carrier mới từ PostgreSQL để đồng bộ lên Neo4j.
  - Nút **`Sync Docs`** ngay trên thanh trạng thái AI Panel (`POST /api/chatbot/knowledge/reindex`) để nạp lại ngay lập tức.
- **LLM linh hoạt:** Hỗ trợ OpenRouter trực tiếp (`OPENROUTER_API_KEY`, khuyến nghị `OPENROUTER_MODEL=meta/muse-ember-1.1`), LiteLLM Gateway (`--profile litellm`), hoặc tự động chuyển **Grounded Fallback Mode** nếu chưa cấu hình key.

---

## 🗄️ Cơ Sở Dữ Liệu PostgreSQL 16 (25 Bảng Canonical)

Toàn bộ đặc tả chi tiết từng cột, kiểu dữ liệu, PK/FK, quan hệ ERD và luồng xử lý nằm tại **[docs/SYSTEM_SPECIFICATION.md](docs/SYSTEM_SPECIFICATION.md)**. Tóm tắt 5 nhóm bảng chính:

- **Nghiệp vụ & Chiến dịch (6 bảng):** `employees`, `customers`, `campaigns`, `campaign_targets`, `call_results`, `calls`.
- **Chuỗi thời gian chuẩn Official Baseline (5 bảng):** `calls_stream`, `call_timeseries`, `call_timeseries_error_detail`, `call_timeseries_campaign`, `aggregate_rebuild_queue`.
- **Phát hiện Bất thường & Vòng đời Sự cố (6 bảng):** `runtime_anomalies`, `runtime_anomaly_reviews`, `incident_episode_state`, `detection_incidents`, `detection_reviews`, `detection_evidence` *(cùng bảng `incidents` từ migration 001)*.
- **Tầng Shadow ML, Drift & Quản trị Baseline (6 bảng):** `detection_shadow_state`, `detection_shadow_alerts`, `detection_latency_samples`, `baseline_versions`, `model_adaptation_state`, `adwin_signal_checkpoint`.
- **Kiểm soát Schema (1 bảng):** `schema_migrations` (`001..011`).

---

## 🚀 Hướng Dẫn Khởi Chạy Nhanh (Docker Compose)

### 1. Chạy toàn bộ cụm hệ thống + AI Assistant (Staging)

```bash
git clone -b feat/chatbot-assistant https://github.com/MinhTran110/scc-anomaly-detection.git
git clone -b feat/scc-observability-integration https://github.com/MinhTran110/scc-chatbot.git

cd scc-anomaly-detection
cp .env.example .env
```

**Windows (PowerShell) — cấu hình OpenRouter cho AI Assistant (tùy chọn):**
```powershell
$env:OPENROUTER_API_KEY = "sk-or-v1-..."
$env:OPENROUTER_MODEL   = "meta/muse-ember-1.1"
docker compose up -d db redis neo4j db_init fastapi_v2 worker chatbot_backend frontend
```

**Linux / macOS (Bash):**
```bash
export OPENROUTER_API_KEY="sk-or-v1-..."
export OPENROUTER_MODEL="meta/muse-ember-1.1"
docker compose up -d db redis neo4j db_init fastapi_v2 worker chatbot_backend frontend
```

### 2. Các cổng truy cập mặc định

| Dịch vụ | Địa chỉ | Ghi chú |
| :--- | :--- | :--- |
| **SCC Call Monitor UI (React + Nginx)** | `http://localhost:5173` | Giao diện chính 11 module + AI Assistant |
| **FastAPI v2 & OpenAPI Docs** | `http://localhost:8001/docs` | REST API chính thức |
| **Chatbot GraphRAG Backend** | `http://localhost:8010/health/ready` | Proxy qua `/api/chatbot/*` |
| **Neo4j Browser (Knowledge Graph)** | `http://localhost:7474` | `neo4j` / `scc_neo4j_pass` (Bolt `:7687`) |
| **PostgreSQL 16 (`scc_calls`)** | `localhost:5433` | `postgres` / `postgrespassword` |
| **Redis 7.2 Streams** | `localhost:6380` | `scc_call_stream` & `scc_call_stream:dlq` |

### 3. Bật/tắt Producer giả lập & Chế độ Production

```bash
# Bật / dừng luồng sinh CDR giả lập (mặc định PRODUCER_MODE=redis_only)
docker compose up -d producer
docker compose stop producer

# Chuyển sang Production (khóa simulator + bật RBAC API-Key)
# Đặt SCC_ENV=production, SCC_AUTH_REQUIRED=true và các biến SCC_API_KEY_*
docker compose up -d --no-deps --force-recreate fastapi_v2 worker frontend
```

> **Lưu ý khi rebuild image backend Python:** Do `fastapi_v2` và `worker` dùng chung image `scc_observability_app:v2` (build ở service `db_init`), luôn chạy `docker compose build db_init` trước, sau đó dùng `--no-deps --force-recreate` cho `fastapi_v2` / `worker` để tránh chạy lại `db_init` gây xung đột lock.

---

## 📚 Tài Liệu Đặc Tả & Tham Khảo

- **Đặc tả Hệ thống Toàn diện (Kiến trúc, Luồng, ERD, Full 25-Bảng Schema & API):** [docs/SYSTEM_SPECIFICATION.md](docs/SYSTEM_SPECIFICATION.md)
- Lộ trình chuẩn & ranh giới phạm vi: [docs/CANONICAL_ROADMAP.md](docs/CANONICAL_ROADMAP.md)
- Báo cáo thay đổi hệ thống: [SYSTEM_CHANGE_REPORT.md](SYSTEM_CHANGE_REPORT.md)
- Đánh giá ML / HST / AD-5 Shadow: [docs/ML_VS_HST_AUDIT.md](docs/ML_VS_HST_AUDIT.md), [docs/AD5_MODEL_ADAPTATION_SHADOW.md](docs/AD5_MODEL_ADAPTATION_SHADOW.md)
- Quy trình Git: [docs/GIT_WORKFLOW.md](docs/GIT_WORKFLOW.md)

---

## 👤 Tác Giả & Bản Quyền

- **Tác giả:** [MinhTran110](https://github.com/MinhTran110)
- **Giấy phép:** [MIT License](LICENSE)
