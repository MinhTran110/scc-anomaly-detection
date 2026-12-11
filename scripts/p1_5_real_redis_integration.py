"""Two opt-in Redis integration scenarios for P1.5.

Run inside the Bytewax image with REDIS_HOST/REDIS_PORT set. The script uses
only a dedicated stream/group and cleans them in a finally block. It does not
touch SCC operational streams, PostgreSQL, or alerts.
"""
from __future__ import annotations

import json
import os
import time
from datetime import timedelta
from pathlib import Path

import redis

from streaming.event_time_aggregator import EventTimeAggregator
from streaming.redis_stream_source import RedisStreamPartition


STREAM = os.getenv("P15_TEST_STREAM", "p1_5_real_integration_stream")
GROUP = os.getenv("P15_TEST_GROUP", "p1_5_real_integration_v1")


def cdr(call_id: int, start: str, result: str = "ANSWERED", carrier: str = "VIETTEL"):
    return {
        "call_id": str(call_id), "start_time": start,
        "end_time": start.replace("00+00:00", "10+00:00"), "duration": "10",
        "result_code": result, "carrier": carrier, "employee_id": "2",
    }


def reset(r):
    r.delete(STREAM)
    try:
        r.xgroup_destroy(STREAM, GROUP)
    except redis.ResponseError:
        pass


def scenario_happy_duplicate_late(r):
    reset(r)
    ids = [
        r.xadd(STREAM, cdr(1, "2026-12-11T10:00:00+00:00")),
        r.xadd(STREAM, cdr(1, "2026-12-11T10:00:00+00:00")),
        r.xadd(STREAM, cdr(1, "2026-12-11T10:00:00+00:00", "503_CONGESTION")),
        r.xadd(STREAM, cdr(2, "2026-12-11T10:10:00+00:00", carrier="VNPT")),
    ]
    r.xgroup_create(STREAM, GROUP, id="0-0", mkstream=True)
    source = RedisStreamPartition(r.connection_pool.connection_kwargs["host"], 6379, 0, STREAM, GROUP, "test-a", "0-0", 20, 0)
    items = list(source.next_batch())
    for item in items:
        r.xack(STREAM, GROUP, item.message_id)
    aggregator = EventTimeAggregator(allowed_lateness=timedelta(minutes=5))
    statuses = [aggregator.add(item.cdr) for item in items]
    statuses += [
        aggregator.add(cdr(3, "2026-12-11T10:20:00+00:00")),
        aggregator.add(cdr(4, "2026-12-11T09:00:00+00:00")),
    ]
    pending = r.xpending(STREAM, GROUP)["pending"]
    result = {
        "scenario": "happy_duplicate_late",
        "source_messages": len(ids), "received": len(items),
        "statuses": statuses, "pending_final": pending,
        "too_late": len(aggregator.too_late),
        "window_observations": len(aggregator.observations()),
        "pass": pending == 0 and statuses.count("DUPLICATE") >= 1 and len(aggregator.too_late) == 1,
    }
    source.close(); reset(r)
    return result


def scenario_reclaim(r):
    reset(r)
    r.xgroup_create(STREAM, GROUP, id="$", mkstream=True)
    message_id = r.xadd(STREAM, cdr(10, "2026-12-11T11:00:00+00:00"))
    first = RedisStreamPartition(r.connection_pool.connection_kwargs["host"], 6379, 0, STREAM, GROUP, "test-a", "$", 10, 0)
    first_items = list(first.next_batch())
    pending_before = r.xpending(STREAM, GROUP)["pending"]
    second = RedisStreamPartition(r.connection_pool.connection_kwargs["host"], 6379, 0, STREAM, GROUP, "test-b", "$", 10, 0)
    recovered = list(second.next_batch())
    for item in recovered:
        r.xack(STREAM, GROUP, item.message_id)
    pending_final = r.xpending(STREAM, GROUP)["pending"]
    result = {
        "scenario": "reclaim_after_restart",
        "message_id": message_id, "first_received": len(first_items),
        "pending_before": pending_before, "recovered": len(recovered),
        "pending_final": pending_final,
        "pass": pending_before == 1 and len(recovered) == 1 and pending_final == 0,
    }
    first.close(); second.close(); reset(r)
    return result


def main():
    r = redis.Redis(host=os.getenv("REDIS_HOST", "redis"), port=int(os.getenv("REDIS_PORT", "6379")), decode_responses=True)
    r.ping()
    results = [scenario_happy_duplicate_late(r), scenario_reclaim(r)]
    print(json.dumps({"results": results, "pass": all(item["pass"] for item in results)}, sort_keys=True))
    if not all(item["pass"] for item in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
