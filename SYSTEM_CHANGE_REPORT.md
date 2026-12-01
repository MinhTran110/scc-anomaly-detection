**SYSTEM CHANGE REPORT**
 
  
 
 **1. Phạm vi**
 
 Báo cáo ghi nhận các thay đổi đã thực hiện trực tiếp trên SCC Outbound:
- Giao diện Streamlit.
- Tab Incidents và Error Investigation.
- System Component Map.
- Tối ưu cập nhật và giảm nhấp nháy giao diện.
- Sửa producer và dữ liệu buffer.
- Dependency và Docker.
- Các phần chưa triển khai.
 
 Tài liệu này dùng định dạng văn bản kỹ thuật đơn giản, không dùng biểu tượng, màu chữ hoặc trang trí bảng.
 **2. Navigation**
 
 Navigation cũ:
 
 Dashboard
 
  Analysis
 
  Reports
 
  System
 
  
 
 Navigation hiện tại:
 
 Live Operations
 
  Incidents
 
  Analytics
 
  Reports
 
  System Health
 
  
 
 Vai trò:
- Live Operations: giám sát realtime, KPI và biểu đồ vận hành.
- Incidents: điều tra lỗi, xem evidence và raw call logs.
- Analytics: baseline, risk, seasonality và anomaly analysis.
- Reports: báo cáo tổng hợp.
- System Health: Redis, PostgreSQL, DB Writer và Telegram.
 **3. Live Operations**
 
 Giữ nguyên các chức năng chính:
- Traffic chart.
- Error/interruption-rate chart.
- Baseline và vùng an toàn.
- P1/P2 markers.
- KPI trong ngày.
- Date selector.
- Nhật ký vận hành.
 
 Đã điều chỉnh:
- Bổ sung operational status banner.
- Hiển thị HEALTHY, WARNING và DEGRADED.
- Hiển thị số lượng P1/P2, chế độ LIVE/HISTORICAL và data freshness.
- Auto-refresh chỉ chạy ở Live Operations.
- Chu kỳ auto-refresh khoảng 30 giây.
 
 Logic anomaly detection không thay đổi trong các chỉnh sửa giao diện.
 **4. Incidents và Error Investigation**
 
 Trang Incidents được chuyển sang hướng Error Investigation và Traceability. Không triển khai Incident Management Workflow.
 
 Không có các chức năng:
- Assignment workflow.
- Acknowledge workflow.
- Investigation note persistence.
- Escalation ticket.
- Resolution workflow.
- Phân công nhân sự.
 **4.1. Bộ lọc**
- Ngày tra cứu độc lập với Live Operations.
- Error hoặc Result Code.
- Carrier.
- Call ID.
 **4.2. Error Summary**
 
 Summary được tính từ dữ liệu đã lọc:
- Error code.
- Total events.
- Failed calls.
- Error rate.
- Carrier.
- Số Call ID.
- Time window.
 
 Không hardcode số liệu.
 **4.3. Các khu vực điều tra**
 
 System Component Map
 
  Trace Timeline
 
  Raw Call Logs
 
  
 **5. System Component Map**
 
 Component Trace và Component Topology được gộp thành System Component Map.
 **Call Processing Path**
 
 Outbound Producer / Dialer
 
      ├── Carrier: MOBIFONE
 
      ├── Carrier: VIETTEL
 
      └── Carrier: VNPT
 
  
 
 Carrier là các scope song song được quan sát từ raw data, không phải các bước tuần tự của cùng một cuộc gọi.
 **Data Pipeline Path**
 
 Outbound Producer / Dialer
 
      ↓
 
  Redis Stream
 
      ↓
 
  DB Writer
 
      ↓
 
  PostgreSQL
 
      ↓
 
  call_timeseries
 
  
 **Tương tác**
- Đồ thị dùng Plotly.
- Hỗ trợ zoom, pan và hover.
- Click node để xem detail bên dưới.
- Đã bỏ dropdown Component detail.
- streamlit-plotly-events được dùng để nhận click node.
 **Quy tắc metric**
 
 Với carrier, có thể tính từ raw data:
- Observed events.
- Error events.
- Error rate.
- Status.
 
 Với Producer, Redis, DB Writer, PostgreSQL và call_timeseries, không gán lỗi toàn cục cho component. Các trường error events và error rate được ẩn nếu không có dữ liệu quy kết trực tiếp.
 
 Không hiển thị các trường chưa có telemetry:
 
 Latency
 
  Trace ID
 
  Host/IP
 
  Incoming requests
 
  Outgoing requests
 
  Request rate
 
  P95 latency
 
  P99 latency
 
  Root cause
 
  
 
 Failure point ở result code không phải root cause đã xác minh.
 **6. Trace Timeline và Raw Call Logs**
 
 Trace Timeline hiển thị:
- Timestamp.
- Call ID.
- Result Code.
- Carrier.
- Duration.
- End Time.
 
 Raw Call Logs hiển thị:
- call_id.
- start_time.
- end_time.
- duration.
- result_code.
- carrier.
 
 Có giới hạn số dòng và hỗ trợ download dữ liệu đã lọc.
 
 Chưa có:
 
 trace_id
 
  span_id
 
  parent_span_id
 
  component_id
 
  request_id
 
  sip_call_id
 
  request_timestamp
 
  response_timestamp
 
  latency_ms
 
  
 
 
 **7. Tối ưu giao diện**
 
 Đã thực hiện:
- Cache đọc stream_buffer.csv bằng st.cache_data.
- TTL cache 30 giây.
- Invalidation khi file đổi modification time hoặc size.
- Chỉ auto-refresh Live Operations.
- Không auto-refresh Incidents, Analytics, Reports và System Health.
- Giảm polling DOM của calendar từ 80ms xuống 500ms.
- Giảm số lần đọc lại toàn bộ CSV khi rerun.
- Xóa các dòng chú thích phụ không cần thiết khỏi giao diện.
 **8. Lỗi producer và nguyên nhân**
 
 Producer từng bị dừng với exit code 137. Kernel log xác nhận host bị global OOM.
 
 Nguyên nhân kỹ thuật chính trong producer cũ:
- Đọc toàn bộ stream buffer.
- Chuyển toàn bộ lịch sử thành list of dictionaries.
- Ghép toàn bộ lịch sử với bucket mới.
- Ghi lại toàn bộ CSV sau mỗi bucket.
- Backfill toàn bộ database khi restart.
 
**9. Sửa producer**
 **9.1. Bỏ backfill lặp lại**
 
 Khi producer khởi động:
- Nếu DB1 đã có dữ liệu, bỏ qua initial backfill.
- Chỉ backfill khi DB1 còn rỗng.
 **9.2. Ghi buffer incremental**
 
 Đã chuyển từ ghi lại toàn bộ lịch sử sang append chỉ các record mới của bucket hiện tại.
 **9.3. Giữ đúng schema CSV**
 
 Record mới được chuẩn hóa theo các cột:
 
 call_id
 
  start_time
 
  end_time
 
  duration
 
  result_code
 
  carrier
 
  campaign_id
 
  customer_id
 
  employee_id
 
  
 
 Mục tiêu là ngăn lỗi lệch cột làm start_time trở thành giá trị như 1.
 **10. Làm sạch buffer**
 
 File buffer cũ bị hỏng do producer phiên bản trước ghi lệch schema.
 
 Đã thực hiện:
- Backup:
 
 anomaly_detection_python/data/stream_buffer.csv.corrupt-20261123
 
  
- Tạo lại:
 
 anomaly_detection_python/data/stream_buffer.csv
 
  
 Dashboard được bổ sung cơ chế bỏ qua dòng có start_time không parse được để một dòng lỗi không làm sập toàn bộ giao diện.
 **11. Dependency và Docker**
 
 Đã bổ sung:
 
 pyarrow==15.0.2
 
  streamlit-plotly-events==0.0.6
 
  
 
 pyarrow cần cho Streamlit Custom Component. streamlit-plotly-events dùng để nhận click node từ graph Plotly.
 
 Đã rebuild image và kiểm tra trong container:
 
 pyarrow OK
 
  streamlit_plotly_events OK
 
  
 
 Dashboard trả HTTP 200 sau khi rebuild.
 **12. Database**
 
 Các bảng hiện tại được giữ nguyên:
 
 customers
 
  employees
 
  campaigns
 
  campaign_targets
 
  call_results
 
  calls
 
  calls_stream
 
  call_timeseries
 
  
 
 Migration tối thiểu:
 
 migrations/001_add_incidents.sql
 
  
 
 Migration chỉ tạo bảng incidents và không tạo các bảng workflow.
 
 Không tạo:
 
 incident_events
 
  incident_notes
 
  incident_evidence
 
  incident_resolutions
 
  incident_assignments
 
  incident_activity
 
  
 
 Migration chưa được chạy vào database nếu chưa có yêu cầu áp dụng chính thức.
 **13. Files đã thay đổi**
 
 anomaly_detection_python/dashboard_monitor.py
 
  anomaly_detection_python/producer.py
 
  requirements.txt
 
  SYSTEM_CHANGE_REPORT.md
 
  
 
 Do Docker Compose bind mount source code, dashboard source cũng được đồng bộ tại:
 
 /home/admin/Downloads/scc-outbound-timeseries/anomaly_detection_python/dashboard_monitor.py
 
  
 **14. Kiểm tra đã thực hiện**
- Compile dashboard thành công.
- Compile producer thành công.
- Container dashboard khởi động và trả HTTP 200.
- Redis đang hoạt động.
- PostgreSQL đang hoạt động.
- Dependency pyarrow và streamlit_plotly_events được import thành công trong container.
- Producer đã được sửa để bỏ backfill khi database đã có dữ liệu.
- Producer đã được sửa để append đúng schema.
- Buffer đã được làm sạch.
- Redis Stream và PostgreSQL tiếp tục nhận dữ liệu trong các lần kiểm tra.
 **15. Các phần chưa triển khai**
 
 Chưa có dữ liệu thực tế cho:
 
 trace_id
 
  span_id
 
  parent_span_id
 
  component_id
 
  request_id
 
  sip_call_id
 
  gateway_id
 
  route_id
 
  request_timestamp
 
  response_timestamp
 
  latency_ms
 
  
 
 Chưa có:
- Distributed tracing.
- Request/response timeline theo component.
- Root cause tự động.
- Incident workflow persistence.
- Audit trail.
- Ticketing integration.
- Incident microservice.
 **16. Trạng thái hiện tại**
 
 Live Operations:
- Giữ nguyên chức năng monitoring.
- Có cache và refresh được điều chỉnh.
- Phụ thuộc vào producer chạy ổn định.
 
 Incidents:
- Có bộ lọc ngày, error code, carrier và Call ID.
- Có Error Summary.
- Có System Component Map.
- Có Trace Timeline.
- Có Raw Call Logs.
 
 Producer:
- Đã sửa backfill lặp lại.
- Đã sửa ghi buffer incremental.
- Đã sửa schema append.
- Vẫn cần theo dõi memory khi chạy dài.
 
 Database:
- Các bảng call và analytics không bị mở rộng.
- Chỉ có migration tối thiểu cho bảng incidents.
