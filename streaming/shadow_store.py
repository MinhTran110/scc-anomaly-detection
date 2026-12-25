"""Read-only query store for Bytewax shadow observations.

The store is SQLite-backed and intentionally separate from PostgreSQL
official analytics. It supports latest-revision reads for provisional,
correction and finalized observations without changing the database schema.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any


class ShadowObservationStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS shadow_observations (
            observation_key TEXT NOT NULL, revision INTEGER NOT NULL,
            kind TEXT NOT NULL, classification TEXT NOT NULL,
            window_minutes INTEGER NOT NULL, window_start TEXT NOT NULL,
            window_end TEXT NOT NULL, scope TEXT NOT NULL, dimension TEXT,
            payload TEXT NOT NULL, finalized INTEGER NOT NULL DEFAULT 0,
            source_message_id TEXT, written_at TEXT NOT NULL,
            PRIMARY KEY (observation_key, revision)
        )""")
        self.db.commit()

    @staticmethod
    def key(observation: dict[str, Any]) -> str:
        return "|".join(str(observation.get(name, "")) for name in (
            "window_minutes", "window_start", "scope", "dimension"))

    def put(self, observation: dict[str, Any], *, source_message_id: str | None = None, written_at: str = ""):
        payload = json.dumps(observation, sort_keys=True, default=str)
        self.db.execute("""INSERT OR REPLACE INTO shadow_observations
            (observation_key, revision, kind, classification, window_minutes,
             window_start, window_end, scope, dimension, payload, finalized,
             source_message_id, written_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
            self.key(observation), int(observation.get("revision", 0)),
            observation.get("kind", "UNKNOWN"), observation.get("classification", "UNKNOWN"),
            int(observation.get("window_minutes", 0)), observation.get("window_start", ""),
            observation.get("window_end", ""), observation.get("scope", ""),
            observation.get("dimension"), payload, int(bool(observation.get("finalized"))),
            source_message_id, written_at,
        ))
        self.db.commit()

    def put_many(self, observations: list[tuple[dict[str, Any], str | None, str]]):
        for observation, source_message_id, written_at in observations:
            payload = json.dumps(observation, sort_keys=True, default=str)
            self.db.execute("""INSERT OR REPLACE INTO shadow_observations
                (observation_key, revision, kind, classification, window_minutes,
                 window_start, window_end, scope, dimension, payload, finalized,
                 source_message_id, written_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
                self.key(observation), int(observation.get("revision", 0)),
                observation.get("kind", "UNKNOWN"), observation.get("classification", "UNKNOWN"),
                int(observation.get("window_minutes", 0)), observation.get("window_start", ""),
                observation.get("window_end", ""), observation.get("scope", ""),
                observation.get("dimension"), payload, int(bool(observation.get("finalized"))),
                source_message_id, written_at,
            ))
        self.db.commit()

    def latest(self, *, finalized: bool | None = None, limit: int = 500):
        where = ""
        args: list[Any] = []
        if finalized is not None:
            where = "WHERE finalized = ?"
            args.append(int(finalized))
        rows = self.db.execute(f"""SELECT * FROM shadow_observations
            {where} ORDER BY window_start DESC, revision DESC LIMIT ?""", (*args, limit)).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def close(self):
        self.db.close()
