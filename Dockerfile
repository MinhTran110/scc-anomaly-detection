# Dockerfile: SCC Outbound Anomaly Detection & Enterprise Observability Backend (v2)
# Cross-platform Linux runtime (Windows Docker Desktop & Linux Docker Engine)
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Optimize layer caching: install pinned dependencies before copying source
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Copy backend modules, migrations, schema, and scripts
COPY anomaly_detection_python /app/anomaly_detection_python
COPY api /app/api
COPY migrations /app/migrations
COPY scripts /app/scripts
COPY streaming /app/streaming
COPY timeseries.sql /app/timeseries.sql
COPY shared_dashboard_queries.py /app/shared_dashboard_queries.py

EXPOSE 8001

# Default command serves the FastAPI v2 Observability API
CMD ["python", "-m", "uvicorn", "api.fastapi_app:app", "--host", "0.0.0.0", "--port", "8001"]
