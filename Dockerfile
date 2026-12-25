# Dockerfile: Đóng gói SCC Outbound Anomaly Detection trên nền tảng Linux
FROM python:3.11-slim

# Thiết lập biến môi trường Linux
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive

WORKDIR /app

# Runtime image: dependencies use binary wheels; compiler toolchains are not
# included in the production image.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Tối ưu hóa Docker Layer Cache: cài đặt thư viện trước khi copy mã nguồn
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

# Copy toàn bộ mã nguồn vào container
COPY . /app/

# Shared read-only dashboard query contract for staged/API consumers. The
# active Streamlit runtime is not changed by this image until explicitly
# promoted.
COPY shared_dashboard_queries.py /app/shared_dashboard_queries.py

# Expose cổng Streamlit Dashboard
EXPOSE 8501

# Chạy Dashboard tự động khi khởi động container
CMD ["streamlit", "run", "anomaly_detection_python/dashboard_monitor.py", "--server.port=8501", "--server.address=0.0.0.0"]
