import json
from pathlib import Path


def test_latest_rows_uses_public_grain_and_highest_revision(tmp_path):
    path = tmp_path / "a.jsonl"
    rows = [
        {"window_minutes": 15, "window_start": "2026-12-14T10:00:00+00:00", "scope": "SYSTEM", "dimension": None, "revision": 0, "calls_total": 1},
        {"window_minutes": 15, "window_start": "2026-12-14T10:00:00+00:00", "scope": "SYSTEM", "dimension": None, "revision": 1, "calls_total": 2},
    ]
    path.write_text("\n".join(json.dumps(row) for row in rows))
    from scripts.p1_5_sql_reconciliation import latest_rows
    result = latest_rows(str(path))
    assert len(result) == 1
    assert result[0]["revision"] == 1
    assert result[0]["calls_total"] == 2
