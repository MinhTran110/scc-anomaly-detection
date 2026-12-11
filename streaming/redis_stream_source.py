"""Minimal Bytewax 0.21 Redis Streams source for P1.5 shadow mode.

The source uses a dedicated consumer group and emits message metadata so a
downstream sink can acknowledge only after durable shadow-output handling.
It intentionally does not write PostgreSQL or send alerts.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable

import redis
from bytewax.inputs import FixedPartitionedSource, StatefulSourcePartition

try:
    from anomaly_detection_python.cdr_contract import deserialize_cdr
except ImportError:
    from cdr_contract import deserialize_cdr


@dataclass(frozen=True)
class RedisCDREnvelope:
    stream: str
    group: str
    consumer: str
    message_id: str
    cdr: dict[str, Any]
    received_at: datetime


class RedisStreamPartition(StatefulSourcePartition[RedisCDREnvelope, str]):
    def __init__(self, host: str, port: int, db: int, stream: str, group: str,
                 consumer: str, start_id: str, batch_size: int = 100,
                 reclaim_idle_ms: int = 60_000):
        self._client = redis.Redis(host=host, port=port, db=db, decode_responses=True)
        self._client.ping()
        self.stream = stream
        self.group = group
        self.consumer = consumer
        self.batch_size = batch_size
        self.reclaim_idle_ms = reclaim_idle_ms
        self._last_id = start_id
        self._pending_checked = False
        try:
            self._client.xgroup_create(stream, group, id=start_id, mkstream=True)
        except redis.ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    def next_batch(self) -> Iterable[RedisCDREnvelope]:
        if not self._pending_checked:
            self._pending_checked = True
            messages = self._client.xreadgroup(
                self.group, self.consumer, {self.stream: "0"}, count=self.batch_size, block=0
            )
            if not messages or not any(entries for _, entries in messages):
                messages = self._claim_abandoned()
            if not messages or not any(entries for _, entries in messages):
                messages = self._client.xreadgroup(
                    self.group, self.consumer, {self.stream: ">"}, count=self.batch_size, block=100
                )
        else:
            messages = self._client.xreadgroup(
                self.group, self.consumer, {self.stream: ">"}, count=self.batch_size, block=100
            )
        output: list[RedisCDREnvelope] = []
        for _, entries in messages:
            for message_id, fields in entries:
                cdr = deserialize_cdr(fields)
                self._last_id = message_id
                output.append(RedisCDREnvelope(
                    self.stream, self.group, self.consumer, message_id, cdr,
                    datetime.now(timezone.utc),
                ))
        return output

    def _claim_abandoned(self):
        """Recover messages left pending by another/dead consumer."""
        result = self._client.xautoclaim(
            self.stream,
            self.group,
            self.consumer,
            self.reclaim_idle_ms,
            "0-0",
            count=self.batch_size,
        )
        return [(self.stream, result[1])] if isinstance(result, (list, tuple)) and len(result) > 1 else []

    def next_awake(self):
        return None

    def snapshot(self) -> str:
        return json.dumps({"last_id": self._last_id, "pending_checked": self._pending_checked})

    def close(self) -> None:
        self._client.close()


class RedisStreamSource(FixedPartitionedSource[RedisCDREnvelope, str]):
    """One-partition source; group ownership prevents stealing other groups."""

    def __init__(self, host: str, port: int, db: int, stream: str, group: str,
                 start_id: str = "$", batch_size: int = 100,
                 reclaim_idle_ms: int = 60_000):
        self.host, self.port, self.db = host, port, db
        self.stream, self.group = stream, group
        self.start_id, self.batch_size, self.reclaim_idle_ms = start_id, batch_size, reclaim_idle_ms

    def list_parts(self) -> list[str]:
        return [self.stream]

    def build_part(self, step_id: str, for_part: str, resume_state: str | None) -> RedisStreamPartition:
        last_id = self.start_id
        pending_checked = False
        if resume_state:
            try:
                state = json.loads(resume_state)
                last_id = state.get("last_id", last_id)
                pending_checked = bool(state.get("pending_checked", False))
            except (TypeError, ValueError, json.JSONDecodeError):
                pass
        consumer = f"{step_id}-{for_part}".replace("/", "_")
        partition = RedisStreamPartition(
            self.host, self.port, self.db, for_part, self.group, consumer, last_id,
            self.batch_size, self.reclaim_idle_ms
        )
        # A fresh process must inspect/reclaim Redis pending entries even when
        # Bytewax resumes a snapshot whose source state said pending was
        # already checked by the previous process.
        partition._pending_checked = False
        return partition


def source_from_env() -> RedisStreamSource:
    return RedisStreamSource(
        os.getenv("REDIS_HOST", "redis"),
        int(os.getenv("REDIS_PORT", "6379")),
        int(os.getenv("REDIS_DB", "0")),
        os.getenv("REDIS_STREAM_NAME", "scc_call_stream"),
        os.getenv("BYTEWAX_CONSUMER_GROUP", "bytewax_shadow_v1"),
        os.getenv("BYTEWAX_START_ID", "$"),
        int(os.getenv("BYTEWAX_BATCH_SIZE", "100")),
        int(os.getenv("BYTEWAX_RECLAIM_IDLE_MS", "60000")),
    )
