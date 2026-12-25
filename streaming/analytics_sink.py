"""Shadow analytics sink with durable source-CDR idempotency ledger."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import redis
from bytewax.outputs import FixedPartitionedSink, StatefulSinkPartition
from .shadow_store import ShadowObservationStore
from .time_semantics import time_telemetry


class AnalyticsSinkPartition(StatefulSinkPartition[dict, str]):
    def __init__(self, path, ledger_path, host, port, db):
        self.path = Path(path); self.path.parent.mkdir(parents=True, exist_ok=True)
        self.ledger_path = Path(ledger_path); self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        self.ledger = sqlite3.connect(self.ledger_path)
        self.shadow_store = ShadowObservationStore(os.getenv("BYTEWAX_SHADOW_STORE_PATH", str(self.ledger_path.with_name("shadow.sqlite3"))))
        self.ledger.execute("CREATE TABLE IF NOT EXISTS source_ledger (source_message_id TEXT PRIMARY KEY, call_id TEXT NOT NULL, payload_hash TEXT NOT NULL, observations TEXT NOT NULL, materialized INTEGER NOT NULL DEFAULT 0, acked INTEGER NOT NULL DEFAULT 0)")
        self.ledger.execute("CREATE TABLE IF NOT EXISTS source_archive (source_message_id TEXT PRIMARY KEY, call_id TEXT NOT NULL, payload_hash TEXT NOT NULL, observations TEXT NOT NULL, archive_batch TEXT NOT NULL)")
        self.ledger.commit()
        self.client = redis.Redis(host=host, port=port, db=db, decode_responses=True); self.client.ping()

    def _materialized_in_output(self, source_id: str) -> bool:
        if not self.path.exists():
            return False
        needle = '"source_message_id": ' + json.dumps(source_id)
        with self.path.open("r", encoding="utf-8") as handle:
            return any(needle in line for line in handle)

    def write_batch(self, items):
        with self.path.open("a", encoding="utf-8") as handle:
            for value in items:
                envelope = value["source_envelope"]
                source_id = envelope.message_id
                payload_hash = hashlib.sha256(repr(sorted(envelope.cdr.items())).encode()).hexdigest()
                observations = [dict(item) for item in value["observations"]]
                row = self.ledger.execute("SELECT observations, materialized FROM source_ledger WHERE source_message_id=?", (source_id,)).fetchone()
                archived = self.ledger.execute("SELECT 1 FROM source_archive WHERE source_message_id=?", (source_id,)).fetchone()
                if archived:
                    self._ack(envelope)
                    continue
                if row is None:
                    stored = json.dumps(observations, sort_keys=True, default=str)
                    self.ledger.execute("INSERT INTO source_ledger(source_message_id,call_id,payload_hash,observations) VALUES(?,?,?,?)", (source_id, str(envelope.cdr["call_id"]), payload_hash, stored))
                    self.ledger.commit()
                    row = (stored, 0)
                stored, materialized = row
                observations = json.loads(stored)
                if not materialized and self._materialized_in_output(source_id):
                    self.ledger.execute("UPDATE source_ledger SET materialized=1 WHERE source_message_id=?", (source_id,))
                    self.ledger.commit()
                    materialized = 1
                fault = os.getenv("BYTEWAX_FAULT_INJECT", "")
                if not materialized:
                    if fault == "before_output":
                        raise RuntimeError("controlled fault before output")
                    written_at = datetime.now(timezone.utc).isoformat()
                    pending_shadow = []
                    for observation in observations:
                        output_written_at = datetime.now(timezone.utc).isoformat()
                        output = dict(observation)
                        output.update({"source_message_id": source_id, "call_id": int(envelope.cdr["call_id"]), "payload_hash": payload_hash, "processed_at": written_at})
                        output.update(time_telemetry({**envelope.cdr, "received_at": envelope.received_at.isoformat()}, processed_at=written_at, output_written_at=output_written_at))
                        output["output_written_at"] = output_written_at
                        handle.write(json.dumps(output, sort_keys=True, default=str) + "\n")
                        stored_observation = dict(observation)
                        stored_observation.update({"processed_at": written_at, "output_written_at": output_written_at, "event_time_quality": output["event_time_quality"], "event_time_delay_seconds": output["event_time_delay_seconds"], "processing_duration_seconds": output["processing_duration_seconds"], "persistence_duration_seconds": output["persistence_duration_seconds"], "end_to_end_duration_seconds": output["end_to_end_duration_seconds"], "latency_interpretation": output["latency_interpretation"]})
                        pending_shadow.append((stored_observation, source_id, written_at))
                    self.shadow_store.put_many(pending_shadow)
                    handle.flush(); os.fsync(handle.fileno())
                    if fault in {"after_fsync_before_ack", "after_fsync_before_ledger"}:
                        raise RuntimeError("controlled fault after fsync before ledger/ACK")
                    self.ledger.execute("UPDATE source_ledger SET materialized=1 WHERE source_message_id=?", (source_id,)); self.ledger.commit()
                if fault == "after_ledger_before_ack":
                    raise RuntimeError("controlled fault after ledger before ACK")
                # Commit ACK intent before XACK. A replay after a crash can
                # converge the ledger without rematerializing observations.
                self.ledger.execute("UPDATE source_ledger SET acked=1 WHERE source_message_id=?", (source_id,))
                self.ledger.commit()
                # Durable ACK intent: SET acked=1 is committed before Redis XACK.
                self._ack(envelope)

    def snapshot(self): return "{}"
    def _ack(self, envelope):
        self.client.xack(envelope.stream, envelope.group, envelope.message_id)
    def close(self): self.client.close(); self.ledger.close(); self.shadow_store.close()


class AnalyticsSink(FixedPartitionedSink[dict, str]):
    def __init__(self, path, host, port, db, ledger_path=None):
        self.path, self.host, self.port, self.db = path, host, port, db
        self.ledger_path = ledger_path or str(Path(path).with_suffix(".sqlite3"))
    def list_parts(self): return ["analytics"]
    def build_part(self, step_id, for_part, resume_state): return AnalyticsSinkPartition(self.path, self.ledger_path, self.host, self.port, self.db)
