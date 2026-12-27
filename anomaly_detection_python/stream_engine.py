# stream_engine.py
"""
Stream Engine: Non-blocking Message Broker Client
Hỗ trợ:
1. Redis Stream (XADD, XREADGROUP, XACK) - Chuẩn Production chống lock file.
2. In-Memory Thread-safe Ring Buffer - Tự động kích hoạt khi chưa có Redis server (Fallback Mode).
"""
import os
import json
import logging
import time
from collections import deque
from threading import Lock
from typing import Dict, List, Optional, Tuple

try:
    from cdr_contract import deserialize_cdr, serialize_cdr
except ImportError:
    from anomaly_detection_python.cdr_contract import deserialize_cdr, serialize_cdr

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

class StreamEngine:
    def __init__(self, redis_host: str = None, redis_port: int = None, stream_key: str = "scc_call_stream", max_retries: int = 3):
        if redis_host is None:
            redis_host = os.environ.get("REDIS_HOST", "localhost")
        if redis_port is None:
            redis_port = int(os.environ.get("REDIS_PORT", 6379))
        self.stream_key = stream_key
        self.redis_host = redis_host
        self.redis_port = redis_port
        self.max_retries = max(1, max_retries)
        self.redis_client = None
        self.use_redis = False
        
        # In-Memory fallback buffer (Thread-safe)
        self._local_buffer = deque(maxlen=100000)
        self._lock = Lock()
        
        try:
            import redis
            client = redis.Redis(host=redis_host, port=redis_port, db=0, decode_responses=True, socket_timeout=2)
            client.ping()
            self.redis_client = client
            self.use_redis = True
            logging.info(f"✅ Đã kết nối Redis Stream tại {redis_host}:{redis_port} [Stream Key: {stream_key}]")
            
            # Khởi tạo consumer group nếu chưa có
            try:
                self.redis_client.xgroup_create(stream_key, "scc_aggregator_group", id="0", mkstream=True)
            except Exception:
                pass # Group đã tồn tại
        except Exception as e:
            self.use_redis = False
            logging.warning(f"⚠️ Không thể kết nối Redis ({e}). Tự động kích hoạt chế độ: IN-MEMORY THREAD-SAFE STREAM (Fallback Mode).")

    def publish_call(self, record: dict) -> bool:
        """Publish with bounded retry; never report RAM fallback as durable success."""
        serialized = serialize_cdr(record)
        for attempt in range(self.max_retries):
            if not self.use_redis or self.redis_client is None:
                self._reconnect()
            if self.use_redis and self.redis_client:
                try:
                    maxlen = int(os.environ.get("REDIS_STREAM_MAXLEN", "100000"))
                    try:
                        self.redis_client.xadd(self.stream_key, serialized, maxlen=maxlen, approximate=True)
                    except TypeError:
                        self.redis_client.xadd(self.stream_key, serialized)
                    return True
                except Exception as exc:
                    logging.warning("Redis XADD failed attempt %s/%s: %s", attempt + 1, self.max_retries, exc)
                    # Keep the client for the next bounded attempt. A
                    # transient command failure must not replace a usable
                    # injected/client connection before retrying.
            if attempt + 1 < self.max_retries:
                time.sleep(0.1 * (2 ** attempt))

        logging.error("Redis publish exhausted retries for call_id=%s", record.get("call_id"))
        self.use_redis = False
        return False

    def _reconnect(self) -> bool:
        try:
            import redis
            client = redis.Redis(host=self.redis_host, port=self.redis_port, db=0,
                                 decode_responses=True, socket_timeout=2)
            client.ping()
            self.redis_client = client
            self.use_redis = True
            try:
                client.xgroup_create(self.stream_key, "scc_aggregator_group", id="0", mkstream=True)
            except Exception:
                pass
            return True
        except Exception as exc:
            self.redis_client = None
            self.use_redis = False
            logging.warning("Redis reconnect failed: %s", exc)
            return False

    def read_group(self, consumer: str, count: int = 10, block_ms: int = 1000):
        """Read pending/new messages. Messages remain pending until ACK."""
        if not self.use_redis or not self.redis_client:
            return []
        try:
            kwargs = {"count": count}
            if block_ms and block_ms > 0:
                kwargs["block"] = block_ms
            return self.redis_client.xreadgroup(
                "scc_aggregator_group", consumer,
                {self.stream_key: ">"}, **kwargs
            )
        except Exception as exc:
            self.use_redis = False
            logging.warning("Redis XREADGROUP failed: %s", exc)
            return []

    def read_pending(self, consumer: str, count: int = 10):
        """Replay this consumer's pending messages after a restart."""
        if not self.use_redis or not self.redis_client:
            return []
        try:
            return self.redis_client.xreadgroup(
                "scc_aggregator_group", consumer,
                {self.stream_key: "0"}, count=count, block=0
            )
        except Exception as exc:
            self.use_redis = False
            logging.warning("Redis pending replay failed: %s", exc)
            return []

    def reclaim_pending(self, consumer: str, min_idle_ms: int = 60_000, count: int = 10):
        """Claim abandoned pending messages for recovery by this consumer."""
        if not self.use_redis or not self.redis_client:
            return []
        try:
            result = self.redis_client.xautoclaim(
                self.stream_key, "scc_aggregator_group", consumer,
                min_idle_ms, "0-0", count=count
            )
            return result[1] if isinstance(result, (list, tuple)) and len(result) > 1 else []
        except Exception as exc:
            self.use_redis = False
            logging.warning("Redis pending reclaim failed: %s", exc)
            return []

    def acknowledge(self, message_id: str) -> bool:
        """ACK only after the caller confirms PostgreSQL persistence."""
        if not self.use_redis or not self.redis_client:
            return False
        try:
            return bool(self.redis_client.xack(self.stream_key, "scc_aggregator_group", message_id))
        except Exception as exc:
            logging.warning("Redis XACK failed for %s: %s", message_id, exc)
            self.use_redis = False
            return False

    def process_once(self, consumer: str, persist_callback, count: int = 10,
                     block_ms: int = 1000, reclaim_idle_ms: int = 60_000) -> int:
        """Persist pending/new messages and ACK only after callback succeeds.

        ``persist_callback`` receives a list of validated CDR dictionaries and
        must return truthy only after all required persistence targets succeed.
        A false result leaves the Redis message pending for retry.
        """
        messages = self.read_pending(consumer, count=count)
        if not messages:
            messages = self.reclaim_pending(consumer, min_idle_ms=reclaim_idle_ms, count=count)
        if not messages:
            messages = self.read_group(consumer, count=count, block_ms=block_ms)

        processed = 0
        for _, entries in messages:
            for message_id, payload in entries:
                try:
                    cdr = deserialize_cdr(payload)
                    if persist_callback([cdr]) and self.acknowledge(message_id):
                        processed += 1
                except Exception as exc:
                    logging.error("Message %s remains pending after persistence error: %s", message_id, exc)
        return processed
