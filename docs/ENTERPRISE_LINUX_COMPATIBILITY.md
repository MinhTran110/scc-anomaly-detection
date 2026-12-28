# Enterprise React UI — Linux compatibility mode

This is an opt-in adaptation of `origin/feat/fastapi-react-v2` for the
canonical Linux runtime. It does not start the v2 API, worker, producer,
database initializer, migration runner, or a second pipeline.

```bash
docker compose -p scc-outbound-timeseries \
  -f docker-compose.yml -f docker-compose.enterprise-linux.yml \
  up -d --build enterprise_frontend
```

Open `http://127.0.0.1:5176`.

Nginx proxies `/api/` to the existing canonical `scc_api:8001`. The host API
remains `127.0.0.1:8012`; PostgreSQL remains `127.0.0.1:5433`; Redis remains
`127.0.0.1:6380`.

The v2 write paths are intentionally not enabled: pipeline simulation,
incident review writes, and AD-5 promotion/rollback. HST/ADWIN/AD-5 remain
shadow/manual-review-only. Migration `011_cleanup_duplicate_fks.sql` is not
run.
