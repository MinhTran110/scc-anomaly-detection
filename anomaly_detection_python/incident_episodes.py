"""Deterministic Incident Episode Grouper (separating raw Anomalies from NOC Incidents).

Groups consecutive or closely spaced 15-minute anomaly signals sharing the same
operational root signature into a single Incident Episode so NOC operators
triage one case (e.g. a 45-minute Viettel 503 outage across 3 buckets) instead
of multiple fragmented rows.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Sequence


def _utc(val: Any) -> datetime:
    if isinstance(val, datetime):
        return val.astimezone(timezone.utc) if val.tzinfo else val.replace(tzinfo=timezone.utc)
    dt = datetime.fromisoformat(str(val).strip().replace("Z", "+00:00"))
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _iso(dt: datetime) -> str:
    return _utc(dt).strftime("%Y-%m-%dT%H:%M:%SZ")


def _group_signature(row: Mapping[str, Any]) -> tuple[str, str, str, str]:
    """Compute canonical grouping key so multi-hour contiguous surges/outages merge cleanly."""
    sev = str(row.get("severity") or "P2")
    etype = str(row.get("entity_type") or "SYSTEM")
    eid = str(row.get("entity_id") or "SYSTEM")
    ecode = str(row.get("error_code") or "ANOMALY")
    # Hour-scoped system surges/ML alerts (HOUR_09 -> HOUR_10) belong to the same
    # continuous episode when consecutive 15m buckets fire back-to-back.
    norm_eid = "OUTBOUND_TRAFFIC" if (etype == "SYSTEM" and eid.startswith("HOUR_")) else eid
    return (etype, norm_eid, ecode, sev)


def group_anomalies_into_episodes(
    anomalies: Sequence[Mapping[str, Any]],
    *,
    lifecycle_map: Mapping[str, Mapping[str, Any]] | None = None,
    max_gap_minutes: int = 30,
) -> list[dict[str, Any]]:
    """Merge contiguous anomaly rows into structured Incident Episodes."""
    if not anomalies:
        return []

    by_sig: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in anomalies:
        by_sig[_group_signature(row)].append(dict(row))

    max_gap = timedelta(minutes=max(15, int(max_gap_minutes)))
    episodes: list[dict[str, Any]] = []
    lmap = lifecycle_map or {}

    for (etype, norm_eid, ecode, sev), rows in by_sig.items():
        rows.sort(key=lambda r: (_utc(r["bucket_time"]), int(r["incident_id"])))
        clusters: list[list[dict[str, Any]]] = []
        for r in rows:
            bt = _utc(r["bucket_time"])
            if not clusters:
                clusters.append([r])
                continue
            prev_bt = _utc(clusters[-1][-1]["bucket_time"])
            if bt - prev_bt <= max_gap:
                clusters[-1].append(r)
            else:
                clusters.append([r])

        for cluster in clusters:
            first = cluster[0]
            last = cluster[-1]
            start_dt = _utc(first["bucket_time"])
            end_dt = _utc(last["bucket_time"]) + timedelta(minutes=15)
            duration_min = max(15, int(round((end_dt - start_dt).total_seconds() / 60.0)))
            episode_key = f"EP|{sev}|{etype}|{norm_eid}|{ecode}|{start_dt.strftime('%Y%m%dT%H%M')}"

            member_ids = [int(r["incident_id"]) for r in cluster]
            calls_total = sum(int(r.get("calls_total") or 0) for r in cluster)
            calls_failed = sum(int(r.get("calls_failed") or 0) for r in cluster)
            peak_err = max(float(r.get("error_rate") or 0.0) for r in cluster)
            avg_dur = (
                round(
                    sum(float(r.get("avg_duration") or 0.0) * max(int(r.get("calls_total") or 0), 1) for r in cluster)
                    / max(sum(max(int(r.get("calls_total") or 0), 1) for r in cluster), 1),
                    2,
                )
            )

            # Aggregate review verdict across member buckets
            labels = {str(r.get("review_label") or "UNREVIEWED") for r in cluster}
            if labels == {"CONFIRMED"}:
                verdict = "CONFIRMED"
            elif labels == {"FALSE_POSITIVE"}:
                verdict = "FALSE_POSITIVE"
            elif "CONFIRMED" in labels:
                verdict = "CONFIRMED"
            elif "INCONCLUSIVE" in labels:
                verdict = "INCONCLUSIVE"
            elif "FALSE_POSITIVE" in labels and "UNREVIEWED" not in labels:
                verdict = "FALSE_POSITIVE"
            else:
                verdict = "UNREVIEWED"

            saved_life = lmap.get(episode_key) or {}
            if saved_life.get("lifecycle_status"):
                lifecycle_status = str(saved_life["lifecycle_status"])
            elif verdict in {"CONFIRMED", "FALSE_POSITIVE"}:
                lifecycle_status = "RESOLVED"
            elif verdict == "INCONCLUSIVE":
                lifecycle_status = "ACKNOWLEDGED"
            else:
                lifecycle_status = "OPEN"

            # Choose representative entity display name
            unique_entities = sorted({str(r.get("entity_id") or "") for r in cluster if r.get("entity_id")})
            entity_display = (
                unique_entities[0]
                if len(unique_entities) == 1
                else f"{unique_entities[0]}–{unique_entities[-1]}"
            )

            episodes.append({
                "incident_id": int(first["incident_id"]),
                "episode_key": episode_key,
                "incident_key": str(first.get("incident_key") or episode_key),
                "bucket_time": _iso(start_dt),
                "start_time": _iso(start_dt),
                "end_time": _iso(end_dt),
                "duration_minutes": duration_min,
                "affected_buckets": len(cluster),
                "member_incident_ids": member_ids,
                "severity": sev,
                "detector_name": str(first.get("detector_name") or ""),
                "entity_type": etype,
                "entity_id": entity_display,
                "error_code": None if ecode == "ANOMALY" else ecode,
                "calls_total": calls_total,
                "calls_failed": calls_failed,
                "error_rate": round(calls_failed / calls_total, 6) if calls_total > 0 else round(peak_err, 6),
                "peak_error_rate": round(peak_err, 6),
                "avg_duration": avg_dur,
                "anomaly_score": first.get("anomaly_score"),
                "top_reason": str(first.get("top_reason") or ""),
                "review_label": verdict,
                "lifecycle_status": lifecycle_status,
                "assigned_to": saved_life.get("assigned_to"),
                "acknowledged_at": saved_life.get("acknowledged_at"),
                "resolved_at": saved_life.get("resolved_at"),
                "created_at": str(first.get("created_at") or _iso(start_dt)),
                "updated_at": str(last.get("updated_at") or _iso(end_dt)),
            })

    episodes.sort(key=lambda e: (e["start_time"], e["incident_id"]), reverse=True)
    return episodes
