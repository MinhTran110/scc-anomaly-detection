import sqlite3
from datetime import datetime, timedelta, timezone

from streaming.retention import archive_and_purge_ledger, cleanup_aggregation_state


def test_state_cleanup_keeps_recovery_horizon_and_removes_old_state():
    state = {
        "events": {
            "old": {"start_time": "2026-12-14T00:00:00+00:00"},
            "new": {"start_time": "2026-12-15T00:00:00+00:00"},
        },
        "revisions": {"1|2026-12-14T00:00:00+00:00|SYSTEM|None": 1, "1|2026-12-15T00:00:00+00:00|SYSTEM|None": 2},
        "window_counts": {"1|2026-12-14T00:00:00+00:00|SYSTEM|None": 1, "1|2026-12-15T00:00:00+00:00|SYSTEM|None": 1},
        "too_late": list(range(1200)),
    }
    stats = cleanup_aggregation_state(state, watermark=datetime(2026, 12, 15, tzinfo=timezone.utc), allowed_lateness=timedelta(minutes=15), recovery_safety_margin=timedelta(minutes=15))
    assert "old" not in state["events"] and "new" in state["events"]
    assert len(state["too_late"]) == 1000
    assert stats["events_before"] > stats["events_after"]


def test_archived_ledger_is_removed_only_after_materialized_and_acked():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE source_ledger (source_message_id TEXT PRIMARY KEY, call_id TEXT, payload_hash TEXT, observations TEXT, materialized INTEGER, acked INTEGER)")
    old = '[{"window_end":"2026-12-14T00:01:00+00:00"}]'
    db.execute("INSERT INTO source_ledger VALUES (?,?,?,?,?,?)", ("old", "1", "h", old, 1, 1))
    db.execute("INSERT INTO source_ledger VALUES (?,?,?,?,?,?)", ("live", "2", "h", old, 1, 0))
    result = archive_and_purge_ledger(db, cutoff=datetime(2026, 12, 15, tzinfo=timezone.utc), archive_batch="test")
    assert result["archived"] == 1
    assert db.execute("SELECT COUNT(*) FROM source_ledger").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM source_archive").fetchone()[0] == 1
