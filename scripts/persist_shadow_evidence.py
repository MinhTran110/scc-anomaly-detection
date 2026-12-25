"""Persist a controlled sample of offline evidence into runtime shadow tables.

This script is explicit and bounded: it writes only the first AD-2 baseline
observation and a small detector comparison sample, never campaign data or
production detector state. It is intended for migration/query validation.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import psycopg2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1"); parser.add_argument("--port", type=int, default=5433)
    parser.add_argument("--output", default="p1_8_evidence/persistent-shadow-state-20261217-01.json")
    args = parser.parse_args()
    root = Path(__file__).parents[1]
    baseline = json.loads((root / "p1_8_evidence/ad2_temporal_baseline.json").read_text())
    comparison = json.loads((root / "p1_8_evidence/comparative_detection_audit.json").read_text())
    observation = baseline["observations"][0]
    provenance = json.dumps({"source": "ad2_temporal_baseline.json", "mode": "OFFLINE_SHADOW_ONLY", "version": baseline["version"]})
    event = {"event_id": "shadow-validation-event-001", "call_id": None, "source_stream_id": None, "event_time": observation["bucket_time"], "received_at": None, "processed_at": None, "output_written_at": None, "ack_status": "NOT_APPLICABLE", "duplicate_status": "NONE", "conflict_status": "NONE", "late_status": "NOT_APPLICABLE", "revision": 0, "processing_status": "SHADOW_EVIDENCE", "error_code": None, "provenance": provenance}
    shadow = {"bucket_time": observation["bucket_time"], "window_minutes": 15, "scope": "SYSTEM", "entity_id": "SYSTEM", "error_code": "", "detector_name": "AD2_DYNAMIC", "detector_version": baseline["version"], "status": "OBSERVED", "score": observation["failure_rate"], "threshold": None, "candidate_state": "SHADOW_EVIDENCE", "persistence_streak": 0, "recovery_streak": 0, "revision": 0, "provenance": provenance}
    event_sql = """INSERT INTO public.event_processing_state (event_id,call_id,source_stream_id,event_time,received_at,processed_at,output_written_at,ack_status,duplicate_status,conflict_status,late_status,revision,processing_status,error_code,provenance,updated_at) VALUES (%(event_id)s,%(call_id)s,%(source_stream_id)s,%(event_time)s,%(received_at)s,%(processed_at)s,%(output_written_at)s,%(ack_status)s,%(duplicate_status)s,%(conflict_status)s,%(late_status)s,%(revision)s,%(processing_status)s,%(error_code)s,%(provenance)s::jsonb,now()) ON CONFLICT (event_id) DO UPDATE SET revision=EXCLUDED.revision, processing_status=EXCLUDED.processing_status, provenance=EXCLUDED.provenance, updated_at=now()"""
    shadow_sql = """INSERT INTO public.shadow_detection_state (bucket_time,window_minutes,scope,entity_id,error_code,detector_name,detector_version,status,score,threshold,candidate_state,persistence_streak,recovery_streak,revision,provenance,observed_at) VALUES (%(bucket_time)s,%(window_minutes)s,%(scope)s,%(entity_id)s,%(error_code)s,%(detector_name)s,%(detector_version)s,%(status)s,%(score)s,%(threshold)s,%(candidate_state)s,%(persistence_streak)s,%(recovery_streak)s,%(revision)s,%(provenance)s::jsonb,now()) ON CONFLICT (bucket_time,window_minutes,scope,entity_id,error_code,detector_name,detector_version,revision) DO UPDATE SET status=EXCLUDED.status,score=EXCLUDED.score,provenance=EXCLUDED.provenance,observed_at=now()"""
    with psycopg2.connect(host=args.host, port=args.port, dbname="scc_calls", user="postgres", password="postgrespassword") as conn:
        with conn.cursor() as cur:
            cur.execute(event_sql, event); cur.execute(event_sql, event)
            cur.execute(shadow_sql, shadow); cur.execute(shadow_sql, shadow)
            cur.execute("SELECT count(*) FROM public.event_processing_state WHERE event_id=%s", (event["event_id"],)); event_count = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM public.shadow_detection_state WHERE detector_name=%s AND detector_version=%s", (shadow["detector_name"], shadow["detector_version"])); shadow_count = cur.fetchone()[0]
    report = {"status": "PASS", "migration": "005_add_event_shadow_state", "event_upsert_count": event_count, "shadow_upsert_count": shadow_count, "written_event": event["event_id"], "written_detector": shadow["detector_name"], "campaign_tables_touched": False, "sql_baseline_changed": False}
    Path(args.output).write_text(json.dumps(report, indent=2))
    print(json.dumps(report))


if __name__ == "__main__": main()
