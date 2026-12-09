"""Controlled P1.5 integration harness.

This is a deterministic Redis/Bytewax-boundary model used to test the
consistency contract without touching operational Redis or PostgreSQL.
It models at-least-once delivery, durable checkpoint, output commit and one
ACK per source CDR. The real Bytewax/Redis adapter remains separately tested.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any

from .event_time_aggregator import EventTimeAggregator


def payload_hash(cdr: dict[str, Any]) -> str:
    return sha256(repr(sorted(cdr.items())).encode()).hexdigest()


@dataclass
class ControlledRedis:
    entries: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    pending: dict[str, str] = field(default_factory=dict)
    acked: set[str] = field(default_factory=set)
    sequence: int = 0

    def xadd(self, cdr: dict[str, Any]) -> str:
        self.sequence += 1
        message_id = f"{self.sequence}-0"
        self.entries.append((message_id, deepcopy(cdr)))
        return message_id

    def read(self) -> tuple[str, dict[str, Any]] | None:
        for message_id, cdr in self.entries:
            if message_id not in self.acked and message_id not in self.pending:
                self.pending[message_id] = "worker-a"
                return message_id, deepcopy(cdr)
        return None

    def reclaim(self, worker: str = "worker-b") -> tuple[str, dict[str, Any]] | None:
        for message_id in list(self.pending):
            self.pending[message_id] = worker
            cdr = dict(next(c for mid, c in self.entries if mid == message_id))
            return message_id, cdr
        return None

    def xack(self, message_id: str) -> None:
        self.pending.pop(message_id, None)
        self.acked.add(message_id)


@dataclass
class DurableShadowState:
    processed: dict[int, str] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    revisions: dict[str, int] = field(default_factory=dict)
    checkpointed: bool = False


class ControlledProcessor:
    def __init__(self, redis: ControlledRedis, state: DurableShadowState | None = None):
        self.redis = redis
        self.state = state or DurableShadowState()
        self.output: list[dict[str, Any]] = []
        self.fail_after_state = False

    def process_one(self) -> str:
        item = self.redis.reclaim() if self.redis.pending else self.redis.read()
        if item is None:
            return "EMPTY"
        message_id, cdr = item
        call_id = int(cdr["call_id"])
        digest = payload_hash(cdr)
        if call_id in self.state.processed:
            if self.state.processed[call_id] != digest:
                return "CONFLICT"
            self.redis.xack(message_id)
            return "DUPLICATE"
        self.state.processed[call_id] = digest
        key = f"15|{cdr['start_time'][:16]}|SYSTEM"
        self.state.counts[key] = self.state.counts.get(key, 0) + 1
        self.state.revisions[key] = self.state.revisions.get(key, 0) + 1
        if self.fail_after_state:
            self.fail_after_state = False
            return "CRASHED_AFTER_STATE"
        self.output.append({"key": key, "calls_total": self.state.counts[key], "revision": self.state.revisions[key]})
        self.state.checkpointed = True
        self.redis.xack(message_id)
        return "ACKED"


def valid_cdr(call_id: int, start: str, result: str = "ANSWERED") -> dict[str, Any]:
    return {"call_id": call_id, "start_time": start, "end_time": start, "duration": 0,
            "result_code": result, "carrier": "VIETTEL", "employee_id": 2}
