"""Durable local JSONL sink with Redis ACK after fsync."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import redis
from bytewax.outputs import FixedPartitionedSink, StatefulSinkPartition

from .redis_stream_source import RedisCDREnvelope


class JSONLAckPartition(StatefulSinkPartition[RedisCDREnvelope, str]):
    def __init__(self, path: str, host: str, port: int, db: int):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._client = redis.Redis(host=host, port=port, db=db, decode_responses=True)
        self._client.ping()

    def write_batch(self, items: list[RedisCDREnvelope]) -> None:
        if not items:
            return
        with self.path.open("a", encoding="utf-8") as handle:
            for item in items:
                output_written_at = datetime.now(timezone.utc)
                handle.write(json.dumps({
                    "stream": item.stream,
                    "group": item.group,
                    "consumer": item.consumer,
                    "message_id": item.message_id,
                    "cdr": item.cdr,
                    "received_at": item.received_at.isoformat(),
                    "output_written_at": output_written_at.isoformat(),
                    "receive_delay_seconds": (
                        item.received_at
                        - datetime.fromisoformat(str(item.cdr["start_time"]).replace("Z", "+00:00"))
                    ).total_seconds(),
                }, sort_keys=True, default=str) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        for item in items:
            self._client.xack(item.stream, item.group, item.message_id)

    def snapshot(self) -> str:
        return "{}"

    def close(self) -> None:
        self._client.close()


class JSONLAckSink(FixedPartitionedSink[RedisCDREnvelope, str]):
    def __init__(self, path: str, host: str, port: int, db: int):
        self.path, self.host, self.port, self.db = path, host, port, db

    def list_parts(self) -> list[str]:
        return ["jsonl"]

    def build_part(self, step_id: str, for_part: str, resume_state: str | None) -> JSONLAckPartition:
        return JSONLAckPartition(self.path, self.host, self.port, self.db)
