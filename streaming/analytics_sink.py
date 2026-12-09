"""Shadow analytics sink: fsync observation then ACK its source envelope."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import redis
from bytewax.outputs import FixedPartitionedSink, StatefulSinkPartition


class AnalyticsSinkPartition(StatefulSinkPartition[dict, str]):
    def __init__(self, path, host, port, db):
        self.path = Path(path); self.path.parent.mkdir(parents=True, exist_ok=True)
        self.client = redis.Redis(host=host, port=port, db=db, decode_responses=True); self.client.ping()

    def write_batch(self, items):
        with self.path.open("a", encoding="utf-8") as handle:
            for value in items:
                envelope = value["source_envelope"]
                written_at = datetime.now(timezone.utc).isoformat()
                for observation in value["observations"]:
                    output = dict(observation)
                    output["processed_at"] = written_at
                    handle.write(json.dumps(output, sort_keys=True, default=str) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
                # ACK exactly once per source CDR, after all observations from
                # that CDR are durable in the shadow output.
                self.client.xack(envelope.stream, envelope.group, envelope.message_id)

    def snapshot(self): return "{}"
    def close(self): self.client.close()


class AnalyticsSink(FixedPartitionedSink[dict, str]):
    def __init__(self, path, host, port, db): self.path, self.host, self.port, self.db = path, host, port, db
    def list_parts(self): return ["analytics"]
    def build_part(self, step_id, for_part, resume_state): return AnalyticsSinkPartition(self.path, self.host, self.port, self.db)
