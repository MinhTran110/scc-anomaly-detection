"""Unit tests for the decoupled Redis Stream Consumer + Rebuild Queue Worker."""
from __future__ import annotations

from datetime import datetime

from anomaly_detection_python.stream_consumer_worker import StreamConsumerWorker


class FakeRedis:
    def __init__(self):
        self.dlq_entries = []

    def xadd(self, stream, fields, **kwargs):
        self.dlq_entries.append((stream, fields))
        return "1-0"


class FakeStream:
    def __init__(self, entries):
        self.stream_key = "scc_call_stream"
        self.use_redis = True
        self.redis_client = FakeRedis()
        self._batches = [entries] if entries else []
        self.acked = []

    def read_pending(self, consumer, count=10):
        return []

    def reclaim_pending(self, consumer, min_idle_ms=60_000, count=10):
        return []

    def read_group(self, consumer, count=10, block_ms=0):
        if not self._batches:
            return []
        return [(self.stream_key, self._batches.pop(0))]

    def acknowledge(self, msg_id):
        self.acked.append(msg_id)
        return True


class FakeDBWriter:
    def __init__(self, *, conflict_ids=None, fail_transient=False):
        self.conflict_ids = set(conflict_ids or [])
        self.fail_transient = fail_transient
        self.saved_ids = []
        self.enqueued = []
        self.queue = []
        self.rebuilt = []
        self.finished = []
        self.last_batch_status = {}

    def save_calls_batch(self, records):
        if self.fail_transient:
            self.last_batch_status = {"DB1": {"ok": False, "saved": 0, "error": "connection unavailable"}}
            return 0
        bad = [r["call_id"] for r in records if r["call_id"] in self.conflict_ids]
        if bad:
            self.last_batch_status = {
                "DB1": {"ok": False, "saved": 0, "error": f"Conflicting payload for existing call_id values: {bad}"}
            }
            return 0
        self.saved_ids.extend(r["call_id"] for r in records)
        self.last_batch_status = {"DB1": {"ok": True, "saved": len(records), "error": None}}
        return len(records)

    def enqueue_rebuild_buckets(self, buckets):
        for b in buckets:
            if b not in self.queue:
                self.queue.append(b)
                self.enqueued.append(b)
        return True

    def claim_rebuild_buckets(self, limit=100):
        if not self.queue:
            return []
        batch = self.queue[:limit]
        self.queue = self.queue[limit:]
        return batch

    def _aggregate_affected_buckets(self, buckets):
        self.rebuilt.extend(buckets)
        return True

    def finish_rebuild_buckets(self, buckets, error=None):
        self.finished.append((list(buckets), error))
        return True


class FakeRuntime:
    def __init__(self, mismatches=None):
        self._mismatches = mismatches or []
        self.detected_calls = 0

    def reconcile_raw_vs_aggregate(self):
        return {
            "status": "MATCH" if not self._mismatches else "MISMATCH",
            "mismatch_count": len(self._mismatches),
            "sample_mismatches": [{"bucket_time": b} for b in self._mismatches],
        }

    def scan_and_detect_recent_buckets(self, limit_buckets=50):
        self.detected_calls += 1
        return 2


def _valid_payload(call_id: int) -> dict[str, str]:
    return {
        "call_id": str(call_id),
        "start_time": "2026-12-27 10:05:00",
        "end_time": "2026-12-27 10:06:00",
        "duration": "60",
        "result_code": "ANSWERED",
        "carrier": "VIETTEL",
        "employee_id": "2",
        "campaign_id": "1",
        "customer_id": "10",
    }


def test_worker_drains_valid_batch_enqueues_and_rebuilds():
    stream = FakeStream([("1-1", _valid_payload(101)), ("1-2", _valid_payload(102))])
    writer = FakeDBWriter()
    runtime = FakeRuntime()
    worker = StreamConsumerWorker(stream_engine=stream, db_writer=writer, runtime_adapter=runtime)

    res = worker.drain_once()
    assert res["persisted"] == 2
    assert res["acked"] == 2
    assert res["dlq"] == 0
    assert res["enqueued_buckets"] == 1
    assert res["rebuild_batches"] == 1
    assert res["incidents_detected"] == 2
    assert writer.saved_ids == [101, 102]
    assert writer.rebuilt == [datetime(2026, 12, 27, 10, 0)]


def test_worker_isolates_conflicting_and_malformed_entries_to_dlq():
    stream = FakeStream([
        ("2-1", _valid_payload(201)),
        ("2-2", _valid_payload(202)),  # will trigger conflict
        ("2-3", {"call_id": "bad", "result_code": "INVALID"}),  # fails deserialization
    ])
    writer = FakeDBWriter(conflict_ids={202})
    worker = StreamConsumerWorker(stream_engine=stream, db_writer=writer)

    res = worker.drain_once()
    assert res["persisted"] == 1
    assert res["dlq"] == 2
    assert res["acked"] == 3
    assert writer.saved_ids == [201]
    assert len(stream.redis_client.dlq_entries) == 2


def test_worker_leaves_entries_pending_on_transient_db_outage():
    stream = FakeStream([("3-1", _valid_payload(301))])
    writer = FakeDBWriter(fail_transient=True)
    worker = StreamConsumerWorker(stream_engine=stream, db_writer=writer)

    res = worker.drain_once()
    assert res["persisted"] == 0
    assert res["acked"] == 0
    assert res["pending_retry"] == 1
    assert stream.acked == []


def test_worker_self_heals_unaggregated_buckets():
    stream = FakeStream([])
    writer = FakeDBWriter()
    runtime = FakeRuntime(mismatches=["2026-12-27T11:15:00Z"])
    worker = StreamConsumerWorker(stream_engine=stream, db_writer=writer, runtime_adapter=runtime)

    res = worker.drain_once()
    assert res["self_healed_buckets"] == 1
    assert res["rebuild_batches"] == 1
    assert writer.rebuilt == [datetime(2026, 12, 27, 11, 15)]
