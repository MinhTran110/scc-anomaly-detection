# P1.1 Runtime Optimization Report

## Implemented

### Docker build context

Added `.dockerignore` to exclude virtual environments, Git metadata, Python
caches, secrets, runtime data, tests, documentation and temporary files from
the production build context. This prevents local `venv/` and runtime data
from being copied by `COPY . /app/`.

### Runtime image

Removed `build-essential` from the runtime image. The pinned runtime packages
currently use binary wheels, so a compiler toolchain is not required in the
production image. If a future dependency requires compilation, it should be
built in a separate builder stage rather than added to the runtime image.

### Bounded dashboard raw queries

Added `anomaly_detection_python/dashboard_data.py` and changed the dashboard
PostgreSQL fallback to query a bounded half-open time range. The default raw
window is 10 days and can be configured with `DASHBOARD_RAW_DAYS`, capped at
31 days. The former unbounded `ORDER BY start_time` query was removed.

The helper also provides `load_error_detail()`, which reads the pre-aggregated
`call_timeseries_error_detail` table for carrier/error breakdowns without
loading all raw CDRs into pandas.

## Unchanged contracts

- Result mapping and raw `result_code` values are unchanged.
- Canonical metrics and the 15-minute grain are unchanged.
- Existing anomaly rules and thresholds are unchanged.
- No historical rows were deleted or remapped.

## Next optimization stages

1. Convert dashboard breakdown views to `load_error_detail()`.
2. Split `dashboard_monitor.py` into data, theme, telemetry, incident and view
   modules without changing behavior.
3. Create a producer-specific requirements file/image that excludes Streamlit,
   Plotly, Matplotlib and other dashboard-only dependencies.
4. Measure RSS, query latency and image size before/after each stage.

## Validation

The source-level validation command is:

```bash
python3 -m py_compile anomaly_detection_python/*.py
PYTHONPATH=. pytest -q
```
