"""Controlled UTC realtime CDR fixture for P1.5 validation."""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timedelta, timezone

import redis


def cdr(call_id: int, start: datetime, carrier: str = "VIETTEL", result: str = "ANSWERED"):
    end = start + timedelta(seconds=10)
    return {"call_id": str(call_id), "start_time": start.isoformat(), "end_time": end.isoformat(), "duration": "10", "result_code": result, "carrier": carrier, "employee_id": "2"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="redis")
    parser.add_argument("--port", type=int, default=6379)
    parser.add_argument("--stream", default="p1_5_realtime_validation_stream")
    args = parser.parse_args()
    r = redis.Redis(host=args.host, port=args.port, decode_responses=True)
    r.ping()
    now = datetime.now(timezone.utc)
    records = [
        cdr(980001, now - timedelta(seconds=2)),
        cdr(980002, now - timedelta(seconds=8), "VNPT"),
        cdr(980003, now - timedelta(seconds=20), "MOBIFONE"),
    ]
    ids = [r.xadd(args.stream, item) for item in records]
    print(json.dumps({"mode": "REALTIME", "timezone": "UTC", "published_at": now.isoformat(), "message_ids": ids, "future_dated": any(datetime.fromisoformat(x["start_time"]) > now for x in records)}))


if __name__ == "__main__":
    main()
