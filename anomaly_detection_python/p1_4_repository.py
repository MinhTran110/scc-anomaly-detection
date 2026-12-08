"""Optional PostgreSQL adapter for P1.4 shadow/review persistence.

This adapter is deliberately explicit: callers must provide an approved
connection and opt in themselves. It does not create schemas, send alerts,
or alter the existing System/Carrier detection pipeline.
"""
from __future__ import annotations

from typing import Any, Mapping


class P14Repository:
    """Small transaction-bound adapter with database-enforced idempotency."""

    def __init__(self, connection: Any):
        self.connection = connection

    def create_incident(self, record: Mapping[str, Any]) -> int:
        sql = """
            INSERT INTO public.detection_incidents
              (incident_key, entity_type, entity_id, start_time, end_time,
               error_signature, review_label, evidence_source)
            VALUES (%s,%s,%s,%s,%s,%s,COALESCE(%s,'UNREVIEWED'),%s)
            ON CONFLICT (incident_key) DO UPDATE SET updated_at = now()
            RETURNING incident_id
        """
        with self.connection.cursor() as cur:
            cur.execute(sql, (record["incident_key"], record["entity_type"], record.get("entity_id"),
                              record["start_time"], record.get("end_time"), record.get("error_signature"),
                              record.get("review_label"), record.get("evidence_source")))
            incident_id = cur.fetchone()[0]
        self.connection.commit()
        return int(incident_id)

    def save_evidence(self, record: Mapping[str, Any]) -> None:
        sql = """
            INSERT INTO public.detection_evidence
              (incident_id,candidate_id,bucket_time,entity_type,entity_id,error_signature,
               calls_total,technical_failures,technical_failure_rate,error_count,error_code_rate,
               error_code_share,correlation_id,source_reference)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (candidate_id,bucket_time,entity_type,entity_id,error_signature)
            DO NOTHING
        """
        values = (record.get("incident_id"), record.get("candidate_id"), record["bucket_time"],
                  record["entity_type"], record.get("entity_id"), record.get("error_signature"),
                  record["calls_total"], record["technical_failures"], record.get("technical_failure_rate"),
                  record.get("error_count"), record.get("error_code_rate"), record.get("error_code_share"),
                  record.get("correlation_id"), record["source_reference"])
        with self.connection.cursor() as cur:
            cur.execute(sql, values)
        self.connection.commit()

    def submit_review(self, record: Mapping[str, Any]) -> bool:
        """Append one review and update current label; retries return False."""
        with self.connection.cursor() as cur:
            cur.execute("""
                INSERT INTO public.detection_reviews
                  (incident_id,candidate_id,review_label,reviewer_id,reviewer_reference,rationale,idempotency_key)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (idempotency_key) DO NOTHING
                RETURNING review_id
            """, (record["incident_id"], record.get("candidate_id"), record["review_label"],
                   record.get("reviewer_id"), record.get("reviewer_reference"), record.get("rationale"),
                   record["idempotency_key"]))
            inserted = cur.fetchone() is not None
            if inserted:
                cur.execute("UPDATE public.detection_incidents SET review_label=%s WHERE incident_id=%s",
                             (record["review_label"], record["incident_id"]))
        self.connection.commit()
        return inserted

    def upsert_shadow_state(self, record: Mapping[str, Any]) -> bool:
        """Persist only a newer evaluation; returns whether state advanced."""
        with self.connection.cursor() as cur:
            cur.execute("""
                INSERT INTO public.detection_shadow_state
                  (state_key,entity_type,entity_id,metric,evaluation_version,last_evaluation_id,state,
                   persistence_streak,recovery_streak,bucket_time)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (state_key) DO UPDATE SET
                  last_evaluation_id=EXCLUDED.last_evaluation_id, state=EXCLUDED.state,
                  persistence_streak=EXCLUDED.persistence_streak, recovery_streak=EXCLUDED.recovery_streak,
                  bucket_time=EXCLUDED.bucket_time, updated_at=now()
                WHERE public.detection_shadow_state.last_evaluation_id IS DISTINCT FROM EXCLUDED.last_evaluation_id
                RETURNING state_key
            """, (record["state_key"], record["entity_type"], record.get("entity_id"), record["metric"],
                   record["evaluation_version"], record["last_evaluation_id"], record["state"],
                   record["persistence_streak"], record["recovery_streak"], record.get("bucket_time")))
            advanced = cur.fetchone() is not None
        self.connection.commit()
        return advanced

    def upsert_shadow_alert(self, record: Mapping[str, Any]) -> None:
        with self.connection.cursor() as cur:
            cur.execute("""
                INSERT INTO public.detection_shadow_alerts
                  (alert_key,entity_type,entity_id,metric,error_signature,candidate_id,incident_id,state,
                   first_detected_at,last_observed_at,acknowledged_at,recovered_at,resolved_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (alert_key) DO UPDATE SET state=EXCLUDED.state,
                  last_observed_at=EXCLUDED.last_observed_at,
                  acknowledged_at=EXCLUDED.acknowledged_at,recovered_at=EXCLUDED.recovered_at,
                  resolved_at=EXCLUDED.resolved_at
            """, tuple(record.get(key) for key in (
                "alert_key", "entity_type", "entity_id", "metric", "error_signature", "candidate_id",
                "incident_id", "state", "first_detected_at", "last_observed_at", "acknowledged_at",
                "recovered_at", "resolved_at")))
        self.connection.commit()

    def save_latency(self, record: Mapping[str, Any]) -> None:
        keys = ("candidate_id", "alert_key", "event_time", "received_at", "processed_at",
                "aggregation_completed_at", "detection_evaluation_at", "alert_created_at", "alert_delivered_at")
        with self.connection.cursor() as cur:
            cur.execute("""
                INSERT INTO public.detection_latency_samples
                  (candidate_id,alert_key,event_time,received_at,processed_at,aggregation_completed_at,
                   detection_evaluation_at,alert_created_at,alert_delivered_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (candidate_id,detection_evaluation_at) DO UPDATE SET
                  alert_key=EXCLUDED.alert_key, alert_delivered_at=EXCLUDED.alert_delivered_at
            """, tuple(record.get(key) for key in keys))
        self.connection.commit()
