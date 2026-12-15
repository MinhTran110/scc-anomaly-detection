"""Explicit retention helpers for the isolated Bytewax shadow path.

Retention is event-time based.  Helpers are deliberately explicit so a
cleanup run can be audited and recovery can consult the source archive before
materializing a replayed message.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def cleanup_aggregation_state(
    state: dict[str, Any],
    *,
    watermark: datetime,
    allowed_lateness: timedelta,
    recovery_safety_margin: timedelta,
    max_window_minutes: int = 15,
) -> dict[str, int]:
    """Evict only state that cannot affect a future accepted observation."""
    cutoff = watermark - allowed_lateness - recovery_safety_margin
    event_cutoff = cutoff - timedelta(minutes=max_window_minutes)
    before = {key: len(value) if isinstance(value, dict) else len(value) for key, value in state.items() if key in {"events", "revisions", "window_counts", "too_late"}}
    state["events"] = {
        call_id: event for call_id, event in state.get("events", {}).items()
        if _dt(str(event["start_time"])) > event_cutoff
    }
    def live_window(key: str) -> bool:
        parts = key.split("|", 3)
        if len(parts) != 4:
            return True
        minutes, start = int(parts[0]), _dt(parts[1])
        return start + timedelta(minutes=minutes) > cutoff
    state["revisions"] = {key: value for key, value in state.get("revisions", {}).items() if live_window(key)}
    state["window_counts"] = {key: value for key, value in state.get("window_counts", {}).items() if live_window(key)}
    # Too-late IDs are audit state; retain only a bounded recent suffix.
    state["too_late"] = list(state.get("too_late", []))[-1000:]
    after = {key: len(value) if isinstance(value, dict) else len(value) for key, value in state.items() if key in {"events", "revisions", "window_counts", "too_late"}}
    return {f"{key}_{phase}": value for key, value in before.items() for phase, value in (("before", value), ("after", after.get(key, 0)))}


def archive_and_purge_ledger(
    connection: sqlite3.Connection,
    *,
    cutoff: datetime,
    archive_batch: str,
) -> dict[str, int]:
    """Move only fully materialized/acked, old observations to an archive.

    The archive remains in the same durable SQLite file for this shadow
    implementation.  A later operational deployment may move the archive to
    immutable storage, but must preserve the same lookup contract.
    """
    connection.execute("CREATE TABLE IF NOT EXISTS source_archive (source_message_id TEXT PRIMARY KEY, call_id TEXT NOT NULL, payload_hash TEXT NOT NULL, observations TEXT NOT NULL, archive_batch TEXT NOT NULL)")
    rows = connection.execute("SELECT source_message_id, call_id, payload_hash, observations FROM source_ledger WHERE materialized=1 AND acked=1").fetchall()
    eligible = []
    for source_id, call_id, payload_hash, observations in rows:
        parsed = json.loads(observations)
        if parsed and all(_dt(str(item["window_end"])) <= cutoff for item in parsed if item.get("window_end")):
            eligible.append((source_id, call_id, payload_hash, observations, archive_batch))
    connection.executemany("INSERT OR REPLACE INTO source_archive(source_message_id,call_id,payload_hash,observations,archive_batch) VALUES(?,?,?,?,?)", eligible)
    connection.executemany("DELETE FROM source_ledger WHERE source_message_id=?", [(row[0],) for row in eligible])
    connection.commit()
    return {"eligible": len(eligible), "archived": len(eligible), "remaining_active": connection.execute("SELECT COUNT(*) FROM source_ledger").fetchone()[0]}
