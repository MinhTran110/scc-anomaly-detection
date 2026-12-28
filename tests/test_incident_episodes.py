"""Unit tests for Incident Episode Grouping (Anomalies -> NOC Incidents)."""
from __future__ import annotations

from anomaly_detection_python.incident_episodes import group_anomalies_into_episodes


def test_consecutive_carrier_outage_buckets_merge_into_single_episode():
    raw = [
        {
            "incident_id": 10, "incident_key": "P1_SIP|13:30|VIETTEL|503",
            "bucket_time": "2026-12-28T13:30:00Z", "severity": "P1", "detector_name": "P1_4_STATISTICAL:v1",
            "entity_type": "CARRIER", "entity_id": "VIETTEL", "error_code": "503_CONGESTION",
            "calls_total": 300, "calls_failed": 120, "error_rate": 0.40, "avg_duration": 18.0,
            "top_reason": "Viettel 503 outage", "review_label": "UNREVIEWED",
        },
        {
            "incident_id": 11, "incident_key": "P1_SIP|13:45|VIETTEL|503",
            "bucket_time": "2026-12-28T13:45:00Z", "severity": "P1", "detector_name": "P1_4_STATISTICAL:v1",
            "entity_type": "CARRIER", "entity_id": "VIETTEL", "error_code": "503_CONGESTION",
            "calls_total": 320, "calls_failed": 160, "error_rate": 0.50, "avg_duration": 14.0,
            "top_reason": "Viettel 503 outage", "review_label": "UNREVIEWED",
        },
        {
            "incident_id": 12, "incident_key": "P1_SIP|14:00|VIETTEL|503",
            "bucket_time": "2026-12-28T14:00:00Z", "severity": "P1", "detector_name": "P1_4_STATISTICAL:v1",
            "entity_type": "CARRIER", "entity_id": "VIETTEL", "error_code": "503_CONGESTION",
            "calls_total": 280, "calls_failed": 100, "error_rate": 0.357, "avg_duration": 20.0,
            "top_reason": "Viettel 503 outage", "review_label": "UNREVIEWED",
        },
        # Separate incident 3 hours later -> must NOT merge
        {
            "incident_id": 13, "incident_key": "P1_SIP|17:00|VIETTEL|503",
            "bucket_time": "2026-12-28T17:00:00Z", "severity": "P1", "detector_name": "P1_4_STATISTICAL:v1",
            "entity_type": "CARRIER", "entity_id": "VIETTEL", "error_code": "503_CONGESTION",
            "calls_total": 150, "calls_failed": 60, "error_rate": 0.40, "avg_duration": 15.0,
            "top_reason": "Evening 503 outage", "review_label": "CONFIRMED",
        },
    ]

    eps = group_anomalies_into_episodes(raw)
    assert len(eps) == 2
    evening, afternoon = eps[0], eps[1]
    assert evening["incident_id"] == 13
    assert evening["affected_buckets"] == 1
    assert evening["lifecycle_status"] == "RESOLVED"

    assert afternoon["incident_id"] == 10
    assert afternoon["affected_buckets"] == 3
    assert afternoon["duration_minutes"] == 45
    assert afternoon["member_incident_ids"] == [10, 11, 12]
    assert afternoon["calls_total"] == 900
    assert afternoon["calls_failed"] == 380
    assert afternoon["lifecycle_status"] == "OPEN"


def test_cross_hour_contiguous_traffic_surge_merges_cleanly():
    raw = [
        {
            "incident_id": 20, "bucket_time": "2026-12-28T09:45:00Z", "severity": "P2",
            "detector_name": "P1_4_STATISTICAL:v1", "entity_type": "SYSTEM", "entity_id": "HOUR_09",
            "error_code": "TRAFFIC_SPIKE", "calls_total": 850, "calls_failed": 12,
            "error_rate": 0.014, "avg_duration": 68.0, "top_reason": "Surge 09h", "review_label": "UNREVIEWED",
        },
        {
            "incident_id": 21, "bucket_time": "2026-12-28T10:00:00Z", "severity": "P2",
            "detector_name": "P1_4_STATISTICAL:v1", "entity_type": "SYSTEM", "entity_id": "HOUR_10",
            "error_code": "TRAFFIC_SPIKE", "calls_total": 890, "calls_failed": 15,
            "error_rate": 0.017, "avg_duration": 70.0, "top_reason": "Surge 10h", "review_label": "UNREVIEWED",
        },
    ]
    eps = group_anomalies_into_episodes(raw)
    assert len(eps) == 1
    assert eps[0]["affected_buckets"] == 2
    assert eps[0]["duration_minutes"] == 30
    assert eps[0]["entity_id"] == "HOUR_09–HOUR_10"
