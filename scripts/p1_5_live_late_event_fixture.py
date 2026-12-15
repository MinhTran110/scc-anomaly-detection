"""Controlled live watermark/late-event fixture on an isolated Redis stream."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import redis


STREAM = "p1_5_live_late_fixture_stream"


def main():
    r = redis.Redis(host=os.getenv("REDIS_HOST", "redis"), port=6379, decode_responses=True)
    r.delete(STREAM)
    base = {"end_time": "2026-12-14T10:00:10+00:00", "duration": "10", "result_code": "ANSWERED", "carrier": "VIETTEL", "employee_id": "2"}
    ids = []
    ids.append(r.xadd(STREAM, {**base, "call_id": "970001", "start_time": "2026-12-14T10:00:00+00:00"}))
    ids.append(r.xadd(STREAM, {**base, "call_id": "970002", "start_time": "2026-12-14T10:10:00+00:00"}))
    # Event-time 10:05 arrives after the newer 10:10 event: late but within a
    # 15-minute allowed-lateness validation policy.
    ids.append(r.xadd(STREAM, {**base, "call_id": "970003", "start_time": "2026-12-14T10:05:00+00:00"}))
    # Event-time 09:00 is beyond the same policy's lateness horizon.
    ids.append(r.xadd(STREAM, {**base, "call_id": "970004", "start_time": "2026-12-14T09:00:00+00:00"}))
    print(json.dumps({"stream": STREAM, "message_ids": ids, "fixture": "on_time_late_too_late"}))


if __name__ == "__main__":
    main()
