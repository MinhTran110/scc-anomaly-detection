#!/usr/bin/env bash
set -euo pipefail

IMAGE="${IMAGE:-scc_dashboard_staging:source-unification-20261216-01}"
NAME="${NAME:-scc_dashboard_staging}"
PORT="${PORT:-8502}"

docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d \
  --name "$NAME" \
  --add-host=host.docker.internal:host-gateway \
  -p "127.0.0.1:${PORT}:8501" \
  -e DASHBOARD_DATA_SOURCE=postgres \
  -e DB_HOST=host.docker.internal \
  -e DB_PORT=5433 \
  -e DB_NAME=scc_calls \
  -e DB_USER=postgres \
  -e DB_PASSWORD=postgrespassword \
  -e REDIS_HOST=host.docker.internal \
  -e REDIS_PORT=6380 \
  -e ALLOW_RUNTIME_SCHEMA_INIT=false \
  "$IMAGE" \
  streamlit run anomaly_detection_python/dashboard_monitor.py --server.port=8501 --server.address=0.0.0.0

echo "Streamlit staging: http://127.0.0.1:${PORT}"
