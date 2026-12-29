# Đặc Tả Hệ Thống (System Specification) — SCC Call Monitor & GraphRAG AI Platform

> **Phiên bản tài liệu:** v2.5 (Cập nhật ngày 2026-12-29)  
> **Phạm vi:** Toàn bộ kiến trúc End-to-End, luồng dữ liệu, 11 module UI, 25 bảng PostgreSQL (đối chiếu trực tiếp `information_schema`), tầng Shadow ML/ADWIN/Governance, Root-Cause Engine, GraphRAG AI Assistant và danh mục API.  
> **Nhánh triển khai:** `scc-anomaly-detection` (`feat/chatbot-assistant`) · `scc-chatbot` (`feat/scc-observability-integration`).

---

## 1. Tổng Quan & Ranh Giới Vận Hành (System Charter)

**SCC Call Monitor (`OUTBOUND ANOMALY OPS`)** là nền tảng Enterprise Observability cho trung tâm gọi ra (Outbound Call Center), kết hợp **giám sát hạ tầng viễn thông (SIP/Carrier/PBX)**, **phân tích nghiệp vụ chiến dịch (Campaign/DA Workbench)**, **phát hiện & điều tra bất thường đa tầng**, **quản trị mô hình thích nghi có kiểm soát (Human-in-the-Loop)** và **trợ lý AI Read-Only GraphRAG**.

### Các nguyên tắc bất biến (Hard Contracts)
1. **Official Baseline duy nhất:** PostgreSQL SQL Aggregation 15 phút (`call_timeseries`, `call_timeseries_error_detail`, `call_timeseries_campaign`) là nguồn chân lý chính thức.
2. **Tách biệt Shadow AI (`SHADOW_ONLY`):** `EARLY_1M_5M_SHADOW`, `AD2_DYNAMIC`, `HST_RUNTIME_SHADOW`, `ADWIN_DRIFT`, `LEARNING_CONTROLLER` chạy song song và lưu bảng riêng (`008..010`), **không** tự phát cảnh báo production hay ghi đè baseline.
3. **Human-in-the-Loop:** Không tự động gửi Telegram; mọi chốt nhãn sự cố và nâng cấp ngưỡng baseline (`Promote` / `Rollback`) đều yêu cầu người dùng xác nhận.
4. **Single-Writer Pipeline:** Ở chế độ chuẩn `PRODUCER_MODE=redis_only`, chỉ `scc_worker` được ghi vào các bảng canonical PostgreSQL.
5. **AI Read-Only & Grounded:** AI Assistant không có quyền ghi DB, không bịa số liệu, mọi câu trả lời đều kèm bằng chứng truy xuất (`Live SQL` + `Neo4j Graph` + `Docs`).

---

## 2. Kiến Trúc Tổng Thể & Sơ Đồ Luồng Dữ Liệu

### 2.1 Sơ đồ Kiến trúc & Luồng E2E (Dataflow Architecture)

```mermaid
flowchart TB
    subgraph S1["1. Ingestion & Streaming Layer"]
        PROD["scc_producer\nPRODUCER_MODE=redis_only\nSinh CDR theo cdr_contract"]
        REDIS["scc_redis :6380\nStream: scc_call_stream MAXLEN 100k\nDLQ: scc_call_stream:dlq"]
        PROD -->|"XADD JSON CDR"| REDIS
    end

    subgraph S2["2. Canonical Processing & Shadow Worker"]
        WRK["scc_worker\nstream_consumer_worker.py\nSole Canonical PG Writer"]
        AGG["Incremental 15m Aggregation\ndb_writer.py\nTop Dominant Carrier/Error COUNT DESC"]
        DET["Official P1.4 + ML_RISK Detector\npostgres_runtime.py\nWilson 95% + Z-Score 2.5 + Stuck Bot"]
        SHAD["Shadow Engine SHADOW_ONLY\nearly_detection_shadow.py\n1m/5m/15m + AD2_DYNAMIC + HST 4D"]

        REDIS -->|"XREADGROUP / XAUTOCLAIM / XACK"| WRK
        WRK -->|"Invalid CDR"| REDIS
        WRK --> AGG --> DET --> SHAD
    end

    subgraph S3["3. Canonical Storage PostgreSQL 16 :5433"]
        PG_OPS[("Core CRM & CDR\nemployees, customers, campaigns\ncampaign_targets, call_results, calls")]
        PG_TS[("Official 15m Marts\ncalls_stream, call_timeseries\ncall_timeseries_error_detail\ncall_timeseries_campaign\naggregate_rebuild_queue")]
        PG_INC[("Anomalies & Incidents\nruntime_anomalies, runtime_anomaly_reviews\nincident_episode_state\ndetection_incidents, detection_reviews\ndetection_evidence")]
        PG_ML[("Shadow ML & Governance\ndetection_shadow_state, detection_shadow_alerts\ndetection_latency_samples, baseline_versions\nmodel_adaptation_state, adwin_signal_checkpoint")]

        WRK --> PG_OPS
        AGG --> PG_TS
        DET --> PG_INC
        SHAD --> PG_ML
    end

    subgraph S4["4. Serving API, Root-Cause & Governance"]
        API["scc_fastapi_v2 :8001\n• Root-Cause Isolation root_cause.py\n• Episode Grouper incident_episodes.py\n• ADWIN + Learning Controller\n• RBAC auth_guard.py + SCC_ENV Gate"]
        NGX["scc_frontend Nginx :5173\nDynamic DNS 127.0.0.11"]
        UI["React 18 + TS + ECharts\n11 Modules + AI Side Panel"]

        PG_OPS --> API
        PG_TS --> API
        PG_INC --> API
        PG_ML --> API
        REDIS -.->|"Lag / Pending / DLQ"| API
        API --> NGX --> UI
    end

    subgraph S5["5. Read-Only GraphRAG AI Assistant"]
        NEO[("scc_neo4j :7474 / :7687\nNeo4j 5.26 Community\n28 Entities · 39 Rels")]
        KSTORE[("Local Knowledge Store\n.data/knowledge.json\nHot-Reload Atomic")]
        BOT["scc_chatbot_backend :8010\n• scc-metrics.ts Live SQL\n• MCP Knowledge Server\n• Auto-Watch 180s + Sync API\n• OpenRouter meta/muse-ember-1.1"]

        API -->|"Read-Only Live SQL"| BOT
        NEO <-->|"Bolt GraphRAG"| BOT
        KSTORE <-->|"Lexical Search"| BOT
        BOT --> NGX
    end
```

### 2.2 Sơ đồ Tuần tự Luồng Điều tra Sự cố & Thích nghi Mô hình

```mermaid
sequenceDiagram
    actor NOC as Trực ban NOC / Data Scientist
    participant UI as React SPA :5173
    participant API as FastAPI v2 :8001
    participant PG as PostgreSQL 16
    participant BOT as Chatbot GraphRAG :8010
    participant NEO as Neo4j 5.26

    NOC->>UI: Mở 05. Anomalies hoặc 07. Incidents
    UI->>API: GET /api/v1/anomalies/{id}/context
    API->>PG: Query runtime_anomalies + calls_stream 15m + shadow_alerts
    API-->>UI: Trả window_summary + root_cause + employees + sample_cdrs
    NOC->>UI: Bấm "Investigate with AI"
    UI->>BOT: POST /api/chatbot/chat/stream (message + pageContext.incidentId)
    par Truy xuất song song 3 nguồn
        BOT->>API: GET /anomalies/{id}/context + /incidents/{id} + /summary + /carriers
        BOT->>NEO: Bolt get_entity_details + relationships + subgraph
        BOT->>BOT: MCP search_knowledge (hot-reload knowledge.json)
    end
    BOT-->>UI: Stream kết luận Root Cause + bảng so sánh + call_id + SOP [1][2]
    NOC->>UI: Bấm "Not an Issue" hoặc "Confirm Issue"
    UI->>API: POST /api/v1/anomalies/{id}/review
    API->>PG: Update 15m bucket + sync incident_episode_state + mirror detection_reviews
    NOC->>UI: Mở 08. ML & Drift xem đề xuất nâng baseline
    API->>PG: Chạy ADWIN + Learning Controller -> sinh baseline_versions (SHADOW)
    NOC->>UI: Kiểm tra Before->After & Holdout F1 -> Bấm "Promote"
    UI->>API: POST /api/v1/governance/adaptation/{version}/decision (PROMOTE)
    API->>PG: Đánh dấu ACTIVE (giữ parent để Rollback tức thì)
```

---

## 3. Đặc Tả Cơ Sở Dữ Liệu PostgreSQL 16 (Full 25 Bảng Canonical)

Toàn bộ danh sách bảng, cột, kiểu dữ liệu và khóa ngoại dưới đây được trích xuất trực tiếp từ `information_schema` của database sống `scc_calls` (`localhost:5433`).

### 3.1 Sơ đồ Quan hệ Thực thể (ERD — Các Khóa Ngoại Thực Tế)

```mermaid
erDiagram
    employees ||--o{ campaigns : "manages (manager_id)"
    employees ||--o{ campaigns : "creates (created_by)"
    employees ||--o{ calls : "handles (employee_id)"
    employees ||--o{ calls_stream : "handles (employee_id)"
    employees ||--o{ incidents : "assigned_to"
    employees ||--o{ detection_reviews : "reviews (reviewer_id)"

    customers ||--o{ campaign_targets : "targeted_in (customer_id)"
    customers ||--o{ calls : "called (customer_id)"

    campaigns ||--o{ campaign_targets : "targets (campaign_id)"
    campaigns ||--o{ calls : "tracks (campaign_id)"
    campaigns ||--o{ calls_stream : "streams (campaign_id)"

    call_results ||--o{ calls : "classifies (result_id)"

    runtime_anomalies ||--o{ runtime_anomaly_reviews : "reviewed_by (incident_id)"

    detection_incidents ||--o{ detection_evidence : "evidenced_by (incident_id)"
    detection_incidents ||--o{ detection_reviews : "reviewed_by (incident_id)"
    detection_incidents ||--o{ detection_shadow_alerts : "linked_shadow (incident_id)"
```

> **Ghi chú về liên kết logic (Logical Join — không ràng buộc FK cứng để đảm bảo tốc độ ghi thời gian thực):**
> - `calls_stream.bucket_time` (`floor 15m(start_time)`) → tổng hợp vào `call_timeseries`, `call_timeseries_error_detail`, `call_timeseries_campaign`, `aggregate_rebuild_queue`.
> - `runtime_anomalies.incident_key` ↔ `detection_incidents.incident_key` (đồng bộ 2 chiều khi phát hiện & duyệt nhãn).
> - `runtime_anomalies` (nhóm các khung liền kề ≤ 30p) → `incident_episode_state.episode_key`.
> - `baseline_versions.version` ↔ `model_adaptation_state.candidate_id` ↔ `adwin_signal_checkpoint.signal_name`.

---

### 3.2 Chi tiết Schema Đầy Đủ 25 Bảng

#### Nhóm A — Nghiệp vụ Outbound & CRM (6 bảng)

##### 1. `public.employees` — Nhân viên tổng đài & Quản lý chiến dịch
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `employee_id` | `integer` | NO | **PK** | Mã định danh nhân viên |
| `employee_code` | `varchar(30)` | NO | **UNIQUE** | Mã nhân viên (`MGR001`, `AGT001`…) |
| `full_name` | `text` | NO | — | Họ tên hiển thị |
| `email` | `varchar(100)` | YES | **UNIQUE** | Email công việc |
| `phone` | `varchar(20)` | YES | **UNIQUE** | Số điện thoại nội bộ |
| `position` | `varchar(50)` | NO | — | Chức danh (`Manager`, `Agent`…) |
| `status` | `varchar(20)` | NO | `'active'` | Trạng thái hoạt động |
| `hire_date` | `date` | YES | — | Ngày vào làm |
| `created_at` | `timestamp` | NO | `now()` | Thời điểm tạo bản ghi |

##### 2. `public.customers` — Danh sách Khách hàng mục tiêu
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `customer_id` | `integer` | NO | **PK** | Mã định danh khách hàng |
| `full_name` | `text` | NO | — | Họ tên khách hàng |
| `phone` | `varchar(20)` | NO | — | Số điện thoại gọi ra |
| `email` | `varchar(100)` | YES | — | Email liên hệ |
| `address` | `text` | YES | — | Địa chỉ |
| `created_at` | `timestamp` | NO | `now()` | Thời điểm tạo |

##### 3. `public.campaigns` — Danh mục Chiến dịch gọi ra
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `campaign_id` | `integer` | NO | **PK** | Mã chiến dịch |
| `campaign_name` | `text` | NO | — | Tên chiến dịch |
| `description` | `text` | YES | — | Mô tả nghiệp vụ |
| `start_date` | `date` | NO | — | Ngày bắt đầu |
| `end_date` | `date` | YES | — | Ngày kết thúc (NULL = Ongoing) |
| `status` | `varchar(20)` | NO | `'draft'` | `draft / running / paused / completed / canceled` |
| `manager_id` | `integer` | NO | **FK → `employees.employee_id`** | Quản lý phụ trách chiến dịch |
| `created_by` | `integer` | NO | **FK → `employees.employee_id`** | Người khởi tạo |
| `created_at` | `timestamp` | NO | `now()` | Thời điểm tạo |

##### 4. `public.campaign_targets` — Danh sách Khách hàng gắn vào Chiến dịch
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `campaign_id` | `integer` | NO | **PK, FK → `campaigns.campaign_id`** | Chiến dịch |
| `customer_id` | `integer` | NO | **PK, FK → `customers.customer_id`** | Khách hàng mục tiêu |
| `added_at` | `timestamp` | NO | `now()` | Thời điểm gán |
| `status` | `varchar(20)` | NO | `'queued'` | `queued / in_progress / done / failed / declined` (tự đối soát từ `calls`) |

##### 5. `public.call_results` — Từ điển Mã kết quả cuộc gọi & Phân loại lỗi kỹ thuật
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `result_id` | `integer` | NO | **PK** | Mã kết quả |
| `result_code` | `varchar(50)` | NO | **UNIQUE** | Mã chuẩn (`ANSWERED`, `NO_ANSWER`, `BUSY`, `503_CONGESTION`, `408_REQUEST_TIMEOUT`…) |
| `description` | `text` | NO | — | Mô tả nghiệp vụ |
| `is_system_error` | `boolean` | NO | `false` | `true` cho 5 mã lỗi kỹ thuật SIP (`503`, `500`, `504`, `429`, `408`) |

##### 6. `public.calls` — Nhật ký Cuộc gọi CRM chuẩn hóa
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `call_id` | `bigint` | NO | **PK** | Mã cuộc gọi duy nhất (khớp `calls_stream.call_id`) |
| `start_time` | `timestamp` | NO | — | Thời điểm bắt đầu gọi (UTC) |
| `end_time` | `timestamp` | YES | — | Thời điểm kết thúc |
| `duration` | `integer` | NO | `0` | Thời lượng (giây) |
| `carrier` | `varchar(50)` | NO | `'VIETTEL'` | Nhà mạng (`VIETTEL`, `VNPT`, `MOBIFONE`) |
| `notes` | `text` | YES | — | Ghi chú cuộc gọi |
| `result_id` | `integer` | YES | **FK → `call_results.result_id`** | Kết quả chuẩn hóa |
| `employee_id` | `integer` | NO | **FK → `employees.employee_id`** | Nhân viên thực hiện |
| `customer_id` | `integer` | NO | **FK → `customers.customer_id`** | Khách hàng được gọi |
| `campaign_id` | `integer` | YES | **FK → `campaigns.campaign_id`** | Chiến dịch liên kết |

---

#### Nhóm B — Dữ liệu Stream & Chuỗi Thời Gian Chuẩn Official Baseline (5 bảng)

##### 7. `public.calls_stream` — Bảng CDR thô đổ trực tiếp từ Redis Stream
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `call_id` | `bigint` | NO | **PK** | Mã định danh cuộc gọi (chống trùng lặp idempotent) |
| `start_time` | `timestamp` | YES | — | Event-time gốc (UTC) dùng để gán khung 15 phút |
| `end_time` | `timestamp` | YES | — | Thời điểm kết thúc |
| `duration` | `integer` | YES | — | Thời lượng (giây) |
| `result_code` | `varchar(50)` | YES | — | Mã kết quả trực tiếp |
| `carrier` | `varchar(50)` | YES | `'VIETTEL'` | Nhà mạng outbound |
| `employee_id` | `integer` | YES | **FK → `employees.employee_id`** | Agent thực hiện |
| `campaign_id` | `integer` | YES | **FK → `campaigns.campaign_id`** | Chiến dịch |

##### 8. `public.call_timeseries` — Bảng Tổng hợp 15 phút Chính thức (Official Baseline)
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `bucket_time` | `timestamp` | NO | **PK** | Mốc bắt đầu khung 15 phút (UTC, vd `14:00:00`) |
| `calls_total` | `integer` | NO | `0` | Tổng cuộc gọi trong 15 phút |
| `calls_connected` | `integer` | NO | `0` | Cuộc kết nối (`ANSWERED`, `CALLBACK_REQUESTED`, `NOT_INTERESTED`) |
| `calls_failed` | `integer` | NO | `0` | Tổng lỗi kỹ thuật SIP |
| `failed_carrier` | `varchar(50)` | NO | `'-'` | Nhà mạng có **số lỗi SIP lớn nhất** (`COUNT(*) DESC`) |
| `specific_error` | `varchar(50)` | NO | `'-'` | Mã lỗi SIP có **số lỗi lớn nhất** (`COUNT(*) DESC`) |
| `avg_duration` | `numeric` | NO | `0.0` | Thời lượng trung bình (ACD, giây) |
| `n_employees` | `integer` | NO | `0` | Số agent hoạt động trong khung |
| `is_imputed` | `boolean` | NO | `false` | `true` nếu khung trống được chèn 0 (zero-imputation) |
| `created_at` | `timestamp` | NO | `now()` | Thời điểm tái tổng hợp gần nhất |

##### 9. `public.call_timeseries_error_detail` — Chi tiết Lỗi SIP theo Khung 15p × Nhà mạng × Mã lỗi
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `bucket_time` | `timestamp` | NO | **PK** | Mốc khung 15 phút |
| `carrier` | `varchar(50)` | NO | **PK** | Nhà mạng |
| `error_code` | `varchar(50)` | NO | **PK** | Mã lỗi SIP (`503_CONGESTION`, `408_REQUEST_TIMEOUT`…) |
| `calls_failed` | `integer` | NO | `0` | Số cuộc lỗi cho tổ hợp này |

##### 10. `public.call_timeseries_campaign` — Tổng hợp 15 phút theo Chiến dịch
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `bucket_time` | `timestamp` | NO | **PK** | Mốc khung 15 phút |
| `campaign_id` | `integer` | NO | **PK** (`0`) | Mã chiến dịch |
| `calls_total` | `integer` | NO | `0` | Tổng cuộc gọi của chiến dịch trong khung |
| `calls_answered` | `integer` | NO | `0` | Số cuộc nghe máy (`ANSWERED`) |
| `calls_connected` | `integer` | NO | `0` | Số cuộc kết nối |
| `technical_failures` | `integer` | NO | `0` | Số lỗi kỹ thuật SIP |
| `business_failures` | `integer` | NO | `0` | Số cuộc không nghe/bận/voicemail |
| `unknown_results` | `integer` | NO | `0` | Kết quả chưa phân loại |
| `avg_duration` | `numeric` | NO | `0.0` | Thời lượng trung bình (giây) |
| `n_employees` | `integer` | NO | `0` | Số agent tham gia |
| `is_imputed` | `boolean` | NO | `false` | Đánh dấu khung bù 0 |
| `created_at` | `timestamp` | NO | `now()` | Thời điểm cập nhật |

##### 11. `public.aggregate_rebuild_queue` — Hàng đợi Tự phục hồi Tổng hợp 15 phút
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `bucket_time` | `timestamp` | NO | **PK** | Khung 15 phút cần tính lại |
| `status` | `varchar(20)` | NO | `'PENDING'` | `PENDING / PROCESSING / COMPLETED / FAILED` |
| `attempts` | `integer` | NO | `0` | Số lần thử lại |
| `requested_at` | `timestamp` | NO | `now()` | Thời điểm yêu cầu |
| `locked_at` | `timestamp` | YES | — | Thời điểm worker khóa xử lý |
| `completed_at` | `timestamp` | YES | — | Thời điểm hoàn tất |
| `last_error` | `text` | YES | — | Lỗi cuối cùng nếu thất bại |

---

#### Nhóm C — Phát hiện Bất thường, Vòng đời Sự cố & Phản hồi NOC (7 bảng)

##### 12. `public.runtime_anomalies` — Bảng Bất thường Khung 15 phút Trực tiếp (Phục vụ UI & API)
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `incident_id` | `bigint` | NO | **PK** | ID tự tăng của dòng bất thường |
| `incident_key` | `varchar(200)` | NO | **UNIQUE** | Khóa tất định (vd `P1_SIP\|2026-12-29T14:00:00Z\|VIETTEL\|503_CONGESTION`) |
| `bucket_time` | `timestamp` | NO | — | Mốc khung 15 phút |
| `severity` | `varchar(20)` | NO | — | `P1` / `P2` / `ML_RISK` |
| `detector_name` | `varchar(100)` | NO | — | Tên detector (`P1_4_STATISTICAL:baseline_v1`, `ML_ISOLATION_FOREST_V2`) |
| `entity_type` | `varchar(30)` | NO | — | `CARRIER` hoặc `SYSTEM` |
| `entity_id` | `varchar(100)` | NO | — | `VIETTEL`, `HOUR_11`, `PBX_OUTBOUND`… |
| `error_code` | `varchar(50)` | YES | — | Mã SIP hoặc `TRAFFIC_SPIKE` / `DROP_TRAFFIC` / `QUALITY_DEGRADATION` |
| `calls_total` | `integer` | NO | — | Tổng cuộc gọi chốt khung |
| `calls_failed` | `integer` | NO | — | Tổng lỗi SIP chốt khung |
| `error_rate` | `double precision` | NO | — | Tỷ lệ lỗi kỹ thuật (`0..1`) |
| `avg_duration` | `double precision` | NO | — | Thời lượng trung bình |
| `anomaly_score` | `double precision` | YES | — | Z-score / tỷ lệ lỗi / điểm IF |
| `top_reason` | `text` | NO | — | Mô tả lý do kích hoạt |
| `review_label` | `varchar(30)` | NO | `'UNREVIEWED'` | `UNREVIEWED / CONFIRMED / FALSE_POSITIVE / INCONCLUSIVE` |
| `created_at` | `timestamptz` | NO | `now()` | Thời điểm phát hiện |
| `updated_at` | `timestamptz` | NO | `now()` | Thời điểm cập nhật gần nhất |

##### 13. `public.runtime_anomaly_reviews` — Lịch sử Duyệt nhãn từng Khung/Episode
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `review_id` | `bigint` | NO | **PK** | Mã lượt duyệt |
| `incident_id` | `bigint` | NO | **FK → `runtime_anomalies.incident_id`** | Bản ghi được duyệt |
| `review_label` | `varchar(30)` | NO | — | `CONFIRMED / FALSE_POSITIVE / INCONCLUSIVE` |
| `reviewer` | `varchar(100)` | NO | — | Tên trực ban duyệt |
| `rationale` | `text` | YES | — | Ghi chú giải thích nguyên nhân |
| `submitted_at` | `timestamptz` | NO | `now()` | Thời điểm gửi duyệt |

##### 14. `public.incident_episode_state` — Vòng đời Quản lý Ca Sự cố (Grouped Episodes)
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `episode_key` | `varchar(200)` | NO | **PK** | Khóa Episode (vd `EP\|P2\|SYSTEM\|OUTBOUND_TRAFFIC\|TRAFFIC_SPIKE\|20261230T1045`) |
| `lifecycle_status` | `varchar(20)` | NO | `'OPEN'` | `OPEN → ACKNOWLEDGED → RESOLVED` |
| `assigned_to` | `varchar(100)` | YES | — | Người nhận xử lý |
| `acknowledged_at` | `timestamptz` | YES | — | Thời điểm nhận ca |
| `resolved_at` | `timestamptz` | YES | — | Thời điểm đóng ca |
| `updated_at` | `timestamptz` | NO | `now()` | Thời điểm cập nhật |

##### 15. `public.detection_incidents` — Bảng Sự cố Chuẩn hóa Migration 007 (Ground-Truth Catalog)
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `incident_id` | `bigint` | NO | **PK** | ID sự cố chuẩn 007 |
| `incident_key` | `varchar(150)` | NO | **UNIQUE** | Khóa đối chiếu với `runtime_anomalies` |
| `entity_type` | `varchar(20)` | NO | — | Phạm vi thực thể |
| `entity_id` | `varchar(150)` | YES | — | Tên thực thể |
| `start_time` | `timestamptz` | NO | — | Bắt đầu cửa sổ |
| `end_time` | `timestamptz` | YES | — | Kết thúc cửa sổ |
| `error_signature` | `varchar(150)` | YES | — | Chữ ký lỗi |
| `review_label` | `varchar(30)` | NO | `'UNREVIEWED'` | Nhãn Ground Truth |
| `evidence_source` | `varchar(255)` | YES | — | Nguồn detector |
| `created_at` / `updated_at` | `timestamptz` | NO | `now()` | Dấu thời gian |

##### 16. `public.detection_reviews` — Bản ghi Duyệt Ground-Truth Chuẩn 007 (Idempotent)
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `review_id` | `bigint` | NO | **PK** | Mã lượt duyệt 007 |
| `incident_id` | `bigint` | NO | **FK → `detection_incidents.incident_id`** | Sự cố chuẩn 007 |
| `candidate_id` | `varchar(200)` | YES | — | Detector/candidate liên quan |
| `review_label` | `varchar(30)` | NO | — | Nhãn đánh giá |
| `reviewer_id` | `integer` | YES | **FK → `employees.employee_id`** | Nhân viên duyệt (nếu map ID) |
| `reviewer_reference` | `varchar(150)` | YES | — | Tên/tài khoản người duyệt |
| `rationale` | `text` | YES | — | Lý do |
| `submitted_at` | `timestamptz` | NO | `now()` | Thời điểm duyệt |
| `idempotency_key` | `varchar(200)` | NO | **UNIQUE** | Khóa chống ghi trùng |

##### 17. `public.detection_evidence` — Bằng chứng Định lượng Đính kèm Sự cố (Migration 007)
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `evidence_id` | `bigint` | NO | **PK** | Mã bằng chứng |
| `incident_id` | `bigint` | YES | **FK → `detection_incidents.incident_id`** | Sự cố cha |
| `candidate_id` | `varchar(200)` | YES | **UNIQUE (composite)** | Tên detector |
| `bucket_time` | `timestamptz` | NO | **UNIQUE (composite)** | Mốc khung |
| `entity_type` / `entity_id` | `varchar(20)` / `varchar(150)` | NO / YES | **UNIQUE (composite)** | Thực thể bị ảnh hưởng |
| `error_signature` | `varchar(150)` | YES | **UNIQUE (composite)** | Chữ ký lỗi |
| `calls_total` / `technical_failures` | `integer` | NO | — | Tổng cuộc & tổng lỗi |
| `technical_failure_rate` | `numeric` | YES | — | Tỷ lệ lỗi kỹ thuật |
| `error_count` / `error_code_rate` / `error_code_share` | `integer` / `numeric` | YES | — | Số lượng, tỷ lệ & tỷ trọng mã lỗi |
| `correlation_id` / `source_reference` | `varchar(255)` / `varchar(500)` | YES / NO | — | Mã truy vết nguồn |
| `captured_at` | `timestamptz` | NO | `now()` | Thời điểm chụp |

##### 18. `public.incidents` — Bảng Incident Legacy (Migration 001, giữ tương thích ngược)
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `incident_id` | `bigint` | NO | **PK** | ID sự cố |
| `incident_key` | `varchar(150)` | NO | **UNIQUE** | Khóa duy nhất |
| `priority` / `status` | `varchar(10)` / `varchar(20)` | NO | `'P2'` / `'NEW'` | Mức ưu tiên & trạng thái |
| `error_code` / `anomaly_type` / `carrier` | `varchar(50)` | YES | — | Phân loại lỗi & nhà mạng |
| `affected_service` / `affected_scope` | `varchar(100)` | NO / YES | — | Dịch vụ & phạm vi |
| `detected_at` / `last_seen_at` | `timestamp` | NO | — | Mốc phát hiện đầu/cuối |
| `assigned_to` | `integer` | YES | **FK → `employees.employee_id`** | Người phụ trách |
| `detection_rule` | `varchar(150)` | YES | — | Luật kích hoạt |
| `created_at` / `updated_at` | `timestamp` | NO | `now()` | Dấu thời gian |

---

#### Nhóm D — Tầng Shadow Streaming, ML, Drift & Quản trị Phiên bản (6 bảng)

##### 19. `public.detection_shadow_state` — Trạng thái Máy trạng thái Shadow (Migration 008)
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `state_key` | `varchar(255)` | NO | **PK** | Khóa trạng thái `(candidate\|entity\|metric)` |
| `entity_type` / `entity_id` | `varchar(20)` / `varchar(150)` | NO / YES | — | Phạm vi theo dõi |
| `metric` | `varchar(100)` | NO | — | Chỉ số đánh giá (`early_1m`, `ad2_zscore`, `hst_score`…) |
| `evaluation_version` / `last_evaluation_id` | `varchar(50)` / `varchar(255)` | NO / YES | — | Phiên bản & mã lượt đánh giá |
| `state` | `varchar(40)` | NO | — | `NORMAL / CANDIDATE / OPEN / RECOVERING` |
| `persistence_streak` / `recovery_streak` | `integer` | NO | `0` | Chuỗi bền vững & chuỗi hồi phục |
| `bucket_time` / `updated_at` | `timestamptz` | YES / NO | `now()` | Mốc thời gian |

##### 20. `public.detection_shadow_alerts` — Cảnh báo Shadow (`1m/5m/15m`, `AD2`, `HST`)
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `alert_key` | `varchar(255)` | NO | **PK** | Khóa cảnh báo shadow duy nhất |
| `entity_type` / `entity_id` | `varchar(20)` / `varchar(150)` | NO / YES | — | Phạm vi thực thể |
| `metric` / `error_signature` | `varchar(100)` / `varchar(150)` | NO / YES | — | Chỉ số & chi tiết tín hiệu |
| `candidate_id` | `varchar(200)` | YES | — | `EARLY_1M_SHADOW`, `EARLY_5M_SHADOW`, `AD2_DYNAMIC`, `HST_RUNTIME_SHADOW` |
| `incident_id` | `bigint` | YES | **FK → `detection_incidents.incident_id`** | Liên kết sự cố nếu trùng |
| `state` | `varchar(30)` | NO | — | `OPEN / RESOLVED` |
| `first_detected_at` / `last_observed_at` | `timestamptz` | NO | — | Thời điểm bắt đầu/cuối |
| `acknowledged_at` / `recovered_at` / `resolved_at` | `timestamptz` | YES | — | Mốc vòng đời shadow |

##### 21. `public.detection_latency_samples` — Mẫu đo Độ trễ Luồng Đánh giá Shadow
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `latency_id` | `bigint` | NO | **PK** | Mã mẫu độ trễ |
| `candidate_id` | `varchar(200)` | YES | **UNIQUE (composite)** | Tên detector |
| `alert_key` | `varchar(255)` | YES | — | Cảnh báo liên quan |
| `event_time` / `received_at` / `processed_at` | `timestamptz` | YES | — | Các mốc E2E event-to-process |
| `aggregation_completed_at` / `detection_evaluation_at` | `timestamptz` | YES | **UNIQUE (composite)** | Mốc hoàn tất tổng hợp & đánh giá (tính P50/P95 ms) |
| `alert_created_at` / `alert_delivered_at` / `recorded_at` | `timestamptz` | YES / YES / NO | `now()` | Mốc tạo, giao và ghi nhận |

##### 22. `public.baseline_versions` — Quản trị Phiên bản Ngưỡng Baseline & Rollback
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `version` | `varchar(100)` | NO | **PK** | Tên phiên bản (`baseline_v1`, `slot-adapt-...`) |
| `parent_version` | `varchar(100)` | YES | — | Phiên bản cha để Rollback |
| `status` | `varchar(20)` | NO | — | `ACTIVE / SHADOW / ARCHIVED / ROLLED_BACK` |
| `hour_profiles_json` | `jsonb` | NO | — | JSON `{"8": {"mean": 180, "stddev": 20}, ..., "17": ...}` |
| `adapted_hours_json` | `jsonb` | NO | `'[]'` | Danh sách khung giờ được cập nhật (vd `[15, 16]`) |
| `evaluation_json` | `jsonb` | YES | — | Kết quả đối chứng Holdout (F1, Precision, Recall, TP/FP/TN/FN) |
| `created_at` / `updated_at` | `timestamptz` | NO | `now()` | Dấu thời gian |

##### 23. `public.model_adaptation_state` — Bản ghi Kiểm toán Thích nghi Mô hình (Migration 009)
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `candidate_id` | `varchar(128)` | NO | **PK** | Mã ứng viên thích nghi |
| `parent_model` / `algorithm` / `feature_name` | `varchar(128)` | NO | — | Mô hình cha, thuật toán, đặc trưng |
| `window_size` | `integer` | NO | — | Kích thước cửa sổ dữ liệu |
| `adaptation_window_start` / `end` | `timestamp` | YES | — | Khoảng thời gian thích nghi |
| `controller_action` / `evaluation_status` / `recommendation` | `varchar(64/32/64)` | NO / NO / YES | — | `RECOMMEND_REVIEW`, `EVALUATED`, `ACCEPT_CANDIDATE` |
| `accepted` / `model_update` / `threshold_update` | `boolean` | NO | `false` | Khóa an toàn `SHADOW_ONLY` |
| `candidate_payload` / `evaluation_payload` / `provenance` | `jsonb` | NO | `'{}'` | Chi tiết ngưỡng, đánh giá và nguồn gốc |
| `created_at` / `updated_at` | `timestamptz` | NO | `now()` | Dấu thời gian |

##### 24. `public.adwin_signal_checkpoint` — Checkpoint Trạng thái ADWIN theo Khung giờ (Migration 010)
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `signal_name` | `varchar(64)` | NO | **PK** | Tên tín hiệu/slot (vd `SYSTEM:SYSTEM:h15`) |
| `detector_version` | `varchar(64)` | NO | **PK** | Phiên bản bộ ADWIN (`adwin_time_slot_v1`) |
| `state_version` | `varchar(32)` | NO | `'ad5.adwin.state.v1'` | Schema state |
| `last_event_time` / `last_observation_id` | `timestamptz` / `varchar(256)` | YES | — | Con trỏ chống xử lý trùng |
| `state` | `jsonb` | NO | `'{}'` | Trạng thái cửa sổ ADWIN |
| `revision` | `integer` | NO | `0` | Số thứ tự cập nhật |
| `mode` | `varchar(32)` | NO | `'SHADOW_ONLY'` | Chế độ vận hành |
| `updated_at` | `timestamptz` | NO | `now()` | Thời điểm checkpoint |

---

#### Nhóm E — Kiểm soát Phiên bản Schema (1 bảng)

##### 25. `public.schema_migrations` — Sổ theo dõi Migration `001..011`
| Cột | Kiểu dữ liệu | Null | Ràng buộc / Mặc định | Ý nghĩa |
| :--- | :--- | :---: | :--- | :--- |
| `version` | `varchar(100)` | NO | **PK** | Tên file migration |
| `applied_at` | `timestamp` | NO | `now()` | Thời điểm áp dụng |
| `checksum` | `varchar(128)` | NO | — | Mã kiểm tra toàn vẹn |

---

## 4. Đặc Tả Thuật Toán Phát Hiện, Root-Cause & Thích Nghi ML

### 4.1 8 Detector Đăng Ký & Vai Trò

| Detector | Chế độ | Cơ chế & Ngưỡng chính | Bài toán giải quyết |
| :--- | :--- | :--- | :--- |
| `P1_4_STATIC` | `OFFICIAL_ACTIVE` | • **P1 Drop:** `calls <= 15` (giờ hành chính, baseline `>= 50`)<br>• **P1 SIP:** `calls >= 40`, `failed >= 10`, `err_rate >= Wilson 95%`<br>• **P2 Surge:** `Z >= 2.5` & `calls >= mean + 60` | Lớp bảo vệ chuẩn chính thức trên 15m SQL. |
| `EARLY_1M_5M_SHADOW` | `SHADOW_ONLY` | Tổng hợp event-time 60 giây (`Fast SIP Burst 1m`) & xác nhận bền vững 5 phút (`Sustained Burst 5m`). | Phát hiện sự cố SIP sớm hơn 10–14 phút so với khung 15m. |
| `AD2_DYNAMIC` | `SHADOW_ONLY` | Prequential rolling Z-score theo từng khung giờ & từng nhà mạng (`VIETTEL`, `VNPT`, `MOBIFONE`). | Thích ứng lưu lượng theo từng nhà mạng, giảm báo nhầm. |
| `HST_RUNTIME_SHADOW` | `SHADOW_ONLY` | Half-Space Trees online trên 4 đặc trưng đã trừ nền theo giờ (hour-residualized 4D), 2-sided `dev_z` + KPI gate. | Bắt bất thường đa biến online (`0%` FP trên khung bình thường). |
| `ML_ENGINE_FULL` | `SHADOW_ONLY` | `calls >= 50` và (`ACD <= 6s` hoặc `conn <= 35%`) khi lỗi SIP thấp (`ML_RISK · QUALITY_DEGRADATION`). | Bắt lỗi ngầm kẹt Auto-Dialer/Bot, audio 1 chiều. |
| `ML_IF_ONLY` | `SHADOW_ONLY` | `IsolationForest` 11-feature offline (`isolation_forest.joblib`). | Benchmark offline đối chiếu. |
| `ADWIN_DRIFT` | `SHADOW_ONLY` | Hoeffding adaptive window (`delta = 0.05`, `min_subwindow = 4`) tách riêng cho từng khung giờ `08:00–17:00`. | Phát hiện điểm gãy phân phối lưu lượng theo khung giờ. |
| `LEARNING_CONTROLLER` | `SHADOW_ONLY` | Guardrail 4 điều kiện (`Conf == 0`, `err <= 5%`, `conn >= 45%`, `ACD >= 15s`) + `>= 3` ngày ổn định + `(drift hoặc FP >= 3)`. | Quyết định `SUPPRESS_UPDATE` / `OBSERVE` / `RECOMMEND_REVIEW` và sinh phiên bản `baseline_versions (SHADOW)`. |

### 4.2 Quy tắc Phân tách Nguyên nhân Gốc (`root_cause.py`)

| Tầng nguyên nhân (`primary_layer`) | Điều kiện nhận diện tự động | Hành động khuyến nghị |
| :--- | :--- | :--- |
| **`CARRIER_TRUNK`** | Lỗi SIP kỹ thuật `>= 10` & 1 nhà mạng chiếm `>= 65%` tổng lỗi | Failover trunk sang nhà mạng dự phòng & gửi `call_id` mẫu cho NOC nhà mạng |
| **`PBX_OR_SBC_UPSTREAM`** | Lỗi SIP lan rộng đa nhà mạng (không nhà mạng nào `>= 65%`) | Kiểm tra SBC/PBX nội bộ, firewall, đường truyền chung |
| **`PBX_OR_PIPELINE`** | `DROP_TRAFFIC` (`calls <= 15`) nhưng lỗi SIP `0%`, ASR bình thường | Kiểm tra Producer, Redis lag, Worker & trạng thái dialer |
| **`BOT_OR_AUDIO_QUALITY`** | `ACD <= 8s` hoặc `short_calls <= 10s >= 45%` đồng loạt trên nhiều nhà mạng, lỗi SIP thấp | Tạm dừng kiểm tra kịch bản Auto-Dialer / audio 1 chiều |
| **`AGENT_SCOPED`** | Bất thường chất lượng tập trung `>= 70%` ở 1 nhân viên duy nhất | Kiểm tra thiết bị / line của nhân viên đó |
| **`CAMPAIGN_BURST`** | `TRAFFIC_SPIKE` nhưng `err < 5%` & `ASR >= 45%` | Xác nhận đúng lịch chiến dịch → đánh dấu `Not an Issue` để nâng baseline |
| **`DIALER_PACING_OVERLOAD`** | `TRAFFIC_SPIKE` đi kèm `err >= 5%` | Giảm tốc độ quay số (CPS pacing) hoặc chia tải nhà mạng |

### 4.3 Logic Gom Incident Episodes & Đồng bộ Duyệt nhãn
- **Gom Episode (`incident_episodes.py`):** Gom các dòng `runtime_anomalies` cùng chữ ký `(entity_type, normalized_entity_id, error_code, severity)` có khoảng cách `<= 30 phút` thành 1 Episode duy nhất (các slot `HOUR_xx` chuẩn hóa về `OUTBOUND_TRAFFIC` để không cắt ngang ranh giới giờ).
- **Duyệt đơn khung (`POST /api/v1/anomalies/{id}/review`):** Chỉ gắn nhãn đúng khung 15p đó; đồng bộ `incident_episode_state` sang `ACKNOWLEDGED` nếu mới duyệt một phần, và chỉ tự chuyển `RESOLVED` khi **100% khung con** trong Episode đã được duyệt (`CONFIRMED` hoặc `FALSE_POSITIVE`).
- **Duyệt cả Episode (`POST /api/v1/incidents/{id}/review`):** Lan truyền nhãn xuống toàn bộ khung con và đóng Episode (`RESOLVED`).

---

## 5. Đặc Tả Danh Mục API Chính Thức

### 5.1 FastAPI v2 (`:8001`, proxy qua `/api/v1/*`)

| Nhóm | Method & Endpoint | Mô tả |
| :--- | :--- | :--- |
| **Health & Ops** | `GET /api/v1/health`, `/operations/summary`, `/operations/timeseries` | Trạng thái hệ thống (`env`, `auth_required`, `simulation_enabled`), KPI tổng quan & chuỗi thời gian |
| **Carriers & Errors** | `GET /api/v1/carriers/observations`, `/carriers/{carrier}/detail`, `/errors/breakdown` | Hiệu suất nhà mạng & phân rã lỗi SIP |
| **Analytics** | `GET /api/v1/analytics/business-workbench`, `/analytics/heatmap`, `/analytics/duration-golden-hour` | Golden Hours Matrix, Short-Call Ratio, Dispositions, Agent Leaderboard, Heatmap |
| **Campaigns** | `GET/POST /api/v1/campaigns`, `GET/PATCH /campaigns/{id}`, `POST /campaigns/{id}/targets`, `POST /campaigns/reconcile-targets` | CRUD chiến dịch, gán & đối soát targets (yêu cầu RBAC `CAMPAIGN_MANAGER` khi bật auth) |
| **Anomalies** | `GET /api/v1/anomalies`, `GET /anomalies/{id}/context`, `POST /anomalies/{id}/review`, `GET /anomalies/early-shadow`, `POST /anomalies/early-shadow/run` | Danh sách 15m, bối cảnh + Root-Cause + Sample CDRs, duyệt đơn khung, quét shadow |
| **Logs & Traces** | `GET /api/v1/logs`, `GET /api/v1/logs/{call_id}` | Tìm kiếm CDR & trace chi tiết từng cuộc gọi |
| **Incidents** | `GET /api/v1/incidents`, `GET /incidents/{id}`, `POST /incidents/{id}/lifecycle`, `POST /incidents/{id}/review` | Quản trị Incident Episodes, vòng đời `OPEN/ACK/RESOLVED` & duyệt cả đợt |
| **ML & Governance** | `GET /api/v1/ml/detectors`, `GET /governance/adaptation`, `POST /governance/adaptation/{version}/decision` | 8 detector, ADWIN + Learning Controller, `PROMOTE` / `ROLLBACK` baseline |
| **Data Quality & Pipeline** | `GET /api/v1/data-quality`, `/system/health`, `/pipeline/reconcile`, `POST /pipeline/simulate` | Đối soát `MATCH/SYNCING/MISMATCH`, DLQ, rebuild queue, simulator (bị khóa `403` ở `production`) |

### 5.2 GraphRAG AI Assistant (`:8010`, proxy qua `/api/chatbot/*`)

| Method & Endpoint | Mô tả |
| :--- | :--- |
| `GET /api/chatbot/health` | Kiểm tra kết nối Neo4j (Bolt), Live FastAPI v2 và LLM model |
| `POST /api/chatbot/chat` / `POST /api/chatbot/chat/stream` | Hỏi đáp đa lượt có ngữ cảnh màn hình (`pageContext` + `#incidentId`), trả lời kèm `evidence` + `provenance` |
| `GET /api/chatbot/knowledge/status` | Số tài liệu, chunks, Neo4j entities, chu kỳ Auto-Watch (`180s`) và lần đồng bộ cuối |
| `POST /api/chatbot/knowledge/reindex` | Tái lập chỉ mục nguyên tử `knowledge.json` (hot-reload không cần restart) + đồng bộ Campaign/Carrier lên Neo4j |

---

## 6. Cấu Hình Triển Khai & Vận Hành (Docker Compose)

| Container | Image | Port | Vai trò |
| :--- | :--- | :---: | :--- |
| `scc_postgres` | `postgres:16-alpine` | `5433 → 5432` | Cơ sở dữ liệu chuẩn 25 bảng (`scc_calls`) |
| `scc_redis` | `redis:7.2-alpine` | `6380 → 6379` | Redis Stream (`scc_call_stream`) & DLQ |
| `scc_neo4j` | `neo4j:5.26-community` | `7474`, `7687` | Knowledge Graph cục bộ (không bị proxy chặn) |
| `scc_fastapi_v2` | `scc_observability_app:v2` | `8001` | Backend REST API v2 + Root-Cause + Governance |
| `scc_worker` | `scc_observability_app:v2` | — | Sole DB Writer, 15m Rebuild, Target Reconcile, Shadow Loop |
| `scc_producer` | `scc_observability_app:v2` | — | Bộ sinh CDR giả lập (`PRODUCER_MODE=redis_only`, mặc định tắt khi không test) |
| `scc_chatbot_backend` | `scc_chatbot_backend:v2` | `8010` | GraphRAG AI Assistant + MCP Server + Auto-Watch Sync |
| `scc_frontend` | `scc_observability_frontend:v2` | `5173 → 80` | React 18 SPA + Nginx Reverse Proxy |
