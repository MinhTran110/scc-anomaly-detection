"""Decoupled Redis Stream Consumer + Durable Aggregate Rebuild Queue Worker.

Architecture (Stage 2 -> Stage 3 decoupled pipeline):
  1. Consumes pending, abandoned (XAUTOCLAIM), and new CDR messages from Redis
     Stream ``scc_call_stream`` under consumer group ``scc_aggregator_group``.
  2. Validates each CDR via ``cdr_contract.deserialize_cdr`` and persists
     batches idempotently into PostgreSQL via ``DBWriter.save_calls_batch``.
     - Transient DB errors leave Redis entries PENDING (no XACK) for retry.
     - Poison-pill / schema / call_id conflict entries are isolated, routed to
       a Dead-Letter Stream (``<stream>:dlq``) with error metadata, and XACK'd
       so legacy/corrupted payloads never stall the consumer group.
  3. Enqueues affected 15-minute buckets into ``public.aggregate_rebuild_queue``
     (plus any un-aggregated buckets found by raw-vs-aggregate reconciliation).
  4. Claims and rebuilds ``PENDING`` buckets from ``aggregate_rebuild_queue``
     using ``FOR UPDATE SKIP LOCKED`` via ``DBWriter.process_rebuild_queue``.
  5. Runs ``PostgresRuntimeAdapter.scan_and_detect_recent_buckets`` to update
     ``runtime_anomalies`` / shadow detections.

Does NOT alter canonical SQL aggregation semantics, does NOT enable production
Telegram alerting, and keeps HST & ADWIN strictly in SHADOW_ONLY mode.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from anomaly_detection_python.cdr_contract import deserialize_cdr
    from anomaly_detection_python.db_writer import DBWriter, _load_env_file
    from anomaly_detection_python.pipeline_runtime import _floor_15m, _parse_iso
    from anomaly_detection_python.postgres_runtime import PostgresRuntimeAdapter
    from anomaly_detection_python.stream_engine import StreamEngine
except ImportError:
    from cdr_contract import deserialize_cdr
    from db_writer import DBWriter, _load_env_file
    from pipeline_runtime import _floor_15m, _parse_iso
    from postgres_runtime import PostgresRuntimeAdapter
    from stream_engine import StreamEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


class StreamConsumerWorker:
    """Drains Redis Stream into PostgreSQL and processes aggregate_rebuild_queue."""

    def __init__(
        self,
        *,
        stream_engine: StreamEngine | None = None,
        db_writer: DBWriter | None = None,
        runtime_adapter: PostgresRuntimeAdapter | None = None,
        consumer_name: str | None = None,
        batch_size: int = 250,
        dlq_stream: str | None = None,
    ):
        _load_env_file()
        self.stream = stream_engine or StreamEngine(
            redis_host=os.getenv("REDIS_HOST", "127.0.0.1"),
            redis_port=int(os.getenv("REDIS_PORT", "6379")),
            stream_key=os.getenv("REDIS_STREAM_NAME", "scc_call_stream"),
        )
        self.db_writer = db_writer or DBWriter()
        self.runtime = runtime_adapter
        self.consumer_name = consumer_name or os.getenv("REDIS_CONSUMER_NAME", "scc_worker_1")
        self.batch_size = max(1, min(int(batch_size), 1000))
        self.dlq_stream = dlq_stream or f"{self.stream.stream_key}:dlq"

    def _send_to_dlq(self, message_id: str, payload: dict[str, Any], reason: str) -> None:
        if not self.stream.use_redis or self.stream.redis_client is None:
            return
        try:
            self.stream.redis_client.xadd(
                self.dlq_stream,
                {
                    "source_stream": self.stream.stream_key,
                    "source_message_id": str(message_id),
                    "reason": str(reason)[:500],
                    "quarantined_at": datetime.now(timezone.utc).isoformat(),
                    "payload_json": json.dumps(payload, default=str)[:4000],
                },
                maxlen=50_000,
                approximate=True,
            )
        except Exception as exc:
            logging.warning("[Worker] Failed to append DLQ entry for %s: %s", message_id, exc)

    def _is_permanent_data_error(self, error_text: str | None) -> bool:
        if not error_text:
            return False
        lowered = error_text.lower()
        markers = (
            "conflicting payload",
            "invalid campaign_id",
            "foreign key constraint",
            "violates check constraint",
            "invalid input syntax",
            "missing required",
            "invalid",
        )
        return any(m in lowered for m in markers)

    def _persist_entries(self, entries: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
        """Persist a batch of Redis stream entries with DLQ isolation on poison pills."""
        stats = {
            "read": len(entries),
            "persisted": 0,
            "acked": 0,
            "dlq": 0,
            "pending_retry": 0,
            "affected_buckets": set(),
        }
        valid_pairs: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
        for msg_id, raw_payload in entries:
            try:
                cdr = deserialize_cdr(raw_payload)
                valid_pairs.append((msg_id, raw_payload, cdr))
            except Exception as exc:
                self._send_to_dlq(msg_id, raw_payload, f"deserialization_error: {exc}")
                if self.stream.acknowledge(msg_id):
                    stats["acked"] += 1
                stats["dlq"] += 1

        if not valid_pairs:
            return stats

        # Fast path: batch save all validated CDRs in one DB roundtrip
        batch_cdrs = [cdr for _, _, cdr in valid_pairs]
        saved = self.db_writer.save_calls_batch(batch_cdrs)
        if saved == len(batch_cdrs):
            for msg_id, _, cdr in valid_pairs:
                if self.stream.acknowledge(msg_id):
                    stats["acked"] += 1
                stats["affected_buckets"].add(_floor_15m(_parse_iso(cdr["start_time"])).replace(tzinfo=None))
            stats["persisted"] += saved
            return stats

        # Check whether the batch failed due to a permanent data/conflict error vs transient DB outage
        errors = [
            str(item.get("error") or "")
            for item in getattr(self.db_writer, "last_batch_status", {}).values()
            if not item.get("ok")
        ]
        combined_err = " | ".join(errors)
        if not self._is_permanent_data_error(combined_err):
            # Transient DB failure -> keep ALL entries pending (no XACK) for safe retry
            stats["pending_retry"] += len(valid_pairs)
            logging.warning("[Worker] Transient DB failure; leaving %d entries pending: %s", len(valid_pairs), combined_err)
            return stats

        # Slow path: isolate bad/conflicting entries one-by-one so good entries still commit
        for msg_id, raw_payload, cdr in valid_pairs:
            one_saved = self.db_writer.save_calls_batch([cdr])
            if one_saved == 1:
                if self.stream.acknowledge(msg_id):
                    stats["acked"] += 1
                stats["persisted"] += 1
                stats["affected_buckets"].add(_floor_15m(_parse_iso(cdr["start_time"])).replace(tzinfo=None))
            else:
                one_err = " | ".join(
                    str(item.get("error") or "")
                    for item in getattr(self.db_writer, "last_batch_status", {}).values()
                    if not item.get("ok")
                )
                if self._is_permanent_data_error(one_err):
                    self._send_to_dlq(msg_id, raw_payload, f"db_integrity_error: {one_err}")
                    if self.stream.acknowledge(msg_id):
                        stats["acked"] += 1
                    stats["dlq"] += 1
                else:
                    stats["pending_retry"] += 1
        return stats

    def _fetch_next_entries(self, *, block_ms: int = 0) -> list[tuple[str, dict[str, Any]]]:
        """Priority order: own pending -> abandoned pending (XAUTOCLAIM) -> new group entries."""
        raw = self.stream.read_pending(self.consumer_name, count=self.batch_size)
        entries = self._flatten_entries(raw)
        if entries:
            return entries

        reclaimed = self.stream.reclaim_pending(self.consumer_name, min_idle_ms=60_000, count=self.batch_size)
        if reclaimed:
            return list(reclaimed)

        raw_new = self.stream.read_group(self.consumer_name, count=self.batch_size, block_ms=block_ms)
        return self._flatten_entries(raw_new)

    @staticmethod
    def _flatten_entries(raw_messages: Any) -> list[tuple[str, dict[str, Any]]]:
        entries: list[tuple[str, dict[str, Any]]] = []
        if not raw_messages:
            return entries
        for item in raw_messages:
            if isinstance(item, (list, tuple)) and len(item) == 2 and isinstance(item[1], list):
                entries.extend(item[1])
            elif isinstance(item, (list, tuple)) and len(item) == 2 and isinstance(item[1], dict):
                entries.append(item)
        return entries

    def self_heal_unaggregated_buckets(self, *, exclude: set[str] | None = None) -> list[str]:
        """Detect raw buckets missing/drifted in call_timeseries and enqueue them."""
        if self.runtime is None:
            return []
        rec = self.runtime.reconcile_raw_vs_aggregate()
        if rec.get("mismatch_count", 0) <= 0:
            return []
        skip = exclude or set()
        buckets = []
        for item in rec.get("sample_mismatches", []):
            bt = item.get("bucket_time")
            if bt:
                dt = _parse_iso(bt).replace(tzinfo=None)
                if str(dt) not in skip:
                    buckets.append(dt)
        if buckets:
            self.db_writer.enqueue_rebuild_buckets(buckets)
        return [str(b) for b in buckets]

    def drain_once(self, *, max_batches: int = 500, run_detection: bool = True) -> dict[str, Any]:
        """Drain all currently queued Redis messages, rebuild queue, and detect."""
        totals = {
            "batches": 0,
            "read": 0,
            "persisted": 0,
            "acked": 0,
            "dlq": 0,
            "pending_retry": 0,
            "enqueued_buckets": 0,
            "rebuild_batches": 0,
            "self_healed_buckets": 0,
            "incidents_detected": 0,
        }
        all_buckets: set[datetime] = set()

        if self.stream.use_redis:
            for _ in range(max_batches):
                entries = self._fetch_next_entries(block_ms=0)
                if not entries:
                    break
                res = self._persist_entries(entries)
                totals["batches"] += 1
                totals["read"] += res["read"]
                totals["persisted"] += res["persisted"]
                totals["acked"] += res["acked"]
                totals["dlq"] += res["dlq"]
                totals["pending_retry"] += res["pending_retry"]
                all_buckets.update(res["affected_buckets"])
                if res["pending_retry"] > 0 and res["acked"] == 0:
                    # Stop tight-looping when DB is down
                    break

        if all_buckets:
            self.db_writer.enqueue_rebuild_buckets(sorted(all_buckets))
            totals["enqueued_buckets"] = len(all_buckets)

        # Process aggregate_rebuild_queue AND self-heal until mismatch_count == 0
        seen_healed: set[str] = set()
        for _ in range(50):
            healed = self.self_heal_unaggregated_buckets(exclude=seen_healed)
            seen_healed.update(healed)
            totals["self_healed_buckets"] += len(healed)
            claimed_before = self.db_writer.claim_rebuild_buckets(limit=100)
            if not claimed_before:
                break
            try:
                if not self.db_writer._aggregate_affected_buckets(claimed_before):
                    raise RuntimeError("affected-bucket aggregate failed")
                self.db_writer.finish_rebuild_buckets(claimed_before)
                totals["rebuild_batches"] += 1
            except Exception as exc:
                self.db_writer.finish_rebuild_buckets(claimed_before, str(exc))
                logging.exception("[Worker] Rebuild batch failed")
                break

        if run_detection and self.runtime is not None and (totals["persisted"] > 0 or totals["rebuild_batches"] > 0):
            try:
                if hasattr(self.runtime, "reconcile_campaign_targets"):
                    self.runtime.reconcile_campaign_targets()
            except Exception as exc:
                logging.warning("[Worker] Target reconciliation skipped: %s", exc)
            totals["incidents_detected"] = self.runtime.scan_and_detect_recent_buckets(limit_buckets=50)
            try:
                if hasattr(self.runtime, "run_early_and_shadow_detection"):
                    self.runtime.run_early_and_shadow_detection(limit_cdrs=6000, limit_buckets=200)
            except Exception as exc:
                logging.warning("[Worker] Early/shadow detection skipped: %s", exc)

        return totals

    def run_forever(self, *, poll_interval: float = 1.0) -> None:
        logging.info(
            "🚀 Starting SCC StreamConsumerWorker (consumer=%s, stream=%s, dlq=%s, batch=%d)",
            self.consumer_name,
            self.stream.stream_key,
            self.dlq_stream,
            self.batch_size,
        )
        while True:
            try:
                stats = self.drain_once(max_batches=50, run_detection=True)
                if stats["read"] > 0 or stats["rebuild_batches"] > 0 or stats["self_healed_buckets"] > 0:
                    logging.info("[Worker] Cycle complete: %s", json.dumps(stats))
            except KeyboardInterrupt:
                logging.info("🛑 StreamConsumerWorker stopped by user.")
                break
            except Exception as exc:
                logging.exception("[Worker] Cycle error: %s", exc)
            time.sleep(poll_interval)


def main() -> None:
    parser = argparse.ArgumentParser(description="SCC Redis Stream Consumer & Aggregate Rebuild Queue Worker")
    parser.add_argument("--drain-once", action="store_true", help="Drain current Redis & rebuild backlog once and exit")
    parser.add_argument("--batch-size", type=int, default=250, help="Redis XREADGROUP batch size (default: 250)")
    parser.add_argument("--poll-interval", type=float, default=1.0, help="Loop poll interval in seconds")
    parser.add_argument("--consumer", type=str, default=None, help="Redis consumer name")
    args = parser.parse_args()

    _load_env_file()
    adapter = PostgresRuntimeAdapter()
    worker = StreamConsumerWorker(
        runtime_adapter=adapter,
        consumer_name=args.consumer,
        batch_size=args.batch_size,
    )
    if args.drain_once:
        result = worker.drain_once(max_batches=500, run_detection=True)
        print(json.dumps(result, indent=2))
    else:
        worker.run_forever(poll_interval=args.poll_interval)


if __name__ == "__main__":
    main()
