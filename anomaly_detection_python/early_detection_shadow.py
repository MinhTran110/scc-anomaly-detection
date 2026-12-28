"""Live Multi-Window (1m / 5m / 15m) Early Anomaly Detection + Shadow HST/AD2 Runner.

Strictly SHADOW_ONLY:
  - Never modifies public.call_timeseries (PostgreSQL SQL remains official baseline).
  - Never triggers Telegram or production alerting.
  - Persists shadow state, shadow alerts, and latency telemetry into existing
    canonical migration 008 tables:
      * public.detection_shadow_state
      * public.detection_shadow_alerts
      * public.detection_latency_samples
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Sequence

try:
    from anomaly_detection_python.daily_reporter import compute_dynamic_error_threshold
    from anomaly_detection_python.temporal_baseline import build_temporal_baseline
    from scripts.ws4_3_hst_offline import HSTEnsemble
    from streaming.event_time_aggregator import EventTimeAggregator
except ImportError:
    from daily_reporter import compute_dynamic_error_threshold
    from temporal_baseline import build_temporal_baseline
    from scripts.ws4_3_hst_offline import HSTEnsemble
    from streaming.event_time_aggregator import EventTimeAggregator


def _utc(val: Any) -> datetime:
    if isinstance(val, datetime):
        return val.astimezone(timezone.utc) if val.tzinfo else val.replace(tzinfo=timezone.utc)
    dt = datetime.fromisoformat(str(val).strip().replace("Z", "+00:00"))
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _normalize_cdr_for_aggregator(row: Mapping[str, Any]) -> dict[str, Any]:
    st = _utc(row["start_time"])
    et = _utc(row["end_time"]) if row.get("end_time") else (st + timedelta(seconds=int(row.get("duration") or 0)))
    return {
        "call_id": int(row["call_id"]),
        "start_time": st.isoformat(),
        "end_time": et.isoformat(),
        "duration": max(0, int(row.get("duration") or 0)),
        "result_code": str(row.get("result_code") or "UNKNOWN"),
        "carrier": str(row.get("carrier") or "UNKNOWN"),
        "employee_id": int(row.get("employee_id") or 2),
        "campaign_id": int(row["campaign_id"]) if row.get("campaign_id") is not None else 1,
        "customer_id": int(row["customer_id"]) if row.get("customer_id") is not None else 1,
    }


def evaluate_early_windows(raw_cdrs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Run deterministic 1m / 5m / 15m EventTimeAggregator and detect early SIP bursts."""
    eval_started = datetime.now(timezone.utc)
    agg = EventTimeAggregator(allowed_lateness=timedelta(minutes=15), watermark_lag=timedelta(minutes=1))
    accepted = 0
    for row in raw_cdrs:
        try:
            status = agg.add(_normalize_cdr_for_aggregator(row))
            if status == "ACCEPTED":
                accepted += 1
        except Exception:
            continue

    observations = agg.observations(finalized_only=False)
    # Track per-(window_minutes, scope, entity_id) streak chronologically
    by_entity: dict[tuple[int, str, str], list[Any]] = defaultdict(list)
    window_counts = {1: 0, 5: 0, 15: 0}
    for obs in observations:
        if obs.scope not in {"SYSTEM", "CARRIER"}:
            continue
        window_counts[obs.window_minutes] = window_counts.get(obs.window_minutes, 0) + 1
        eid = str(obs.dimension or "SYSTEM")
        by_entity[(obs.window_minutes, obs.scope, eid)].append(obs)

    shadow_states: list[dict[str, Any]] = []
    shadow_alerts: list[dict[str, Any]] = []

    for (win_m, scope, eid), series in sorted(by_entity.items()):
        series.sort(key=lambda o: o.window_start)
        p_streak = 0
        r_streak = 0
        current_state = "NORMAL"
        last_obs = series[-1]

        for obs in series:
            tot = obs.calls_total
            fail = obs.technical_failures
            rate = fail / tot if tot > 0 else 0.0
            if win_m == 1:
                is_anom = tot >= 8 and fail >= 3 and rate >= 0.25
            elif win_m == 5:
                is_anom = tot >= 20 and fail >= 5 and rate >= 0.15
            else:
                dyn = compute_dynamic_error_threshold(tot)
                is_anom = tot >= 40 and fail >= 10 and rate >= dyn

            if is_anom:
                p_streak += 1
                r_streak = 0
                current_state = "CONFIRMED_SHADOW" if (win_m == 1 and p_streak >= 2) or (win_m >= 5) else "PROVISIONAL_ALERT"
                top_err = obs.error_counts[0][0] if obs.error_counts else "SIP_FAILURE_BURST"
                alert_key = f"EARLY_{win_m}M|{scope}|{eid}|{obs.window_start.strftime('%Y-%m-%dT%H:%M:%SZ')}"
                shadow_alerts.append({
                    "alert_key": alert_key,
                    "entity_type": scope,
                    "entity_id": eid,
                    "metric": f"early_{win_m}m_failure_rate",
                    "error_signature": f"{top_err} ({fail}/{tot}={rate*100:.1f}%)",
                    "candidate_id": f"EARLY_{win_m}M_SHADOW",
                    "window_minutes": win_m,
                    "state": "OPEN" if obs == last_obs else "RESOLVED",
                    "first_detected_at": obs.window_start,
                    "last_observed_at": obs.window_end,
                    "recovered_at": None if obs == last_obs else obs.window_end,
                    "calls_total": tot,
                    "technical_failures": fail,
                    "failure_rate_pct": round(rate * 100.0, 2),
                    "persistence_streak": p_streak,
                })
            else:
                if p_streak > 0:
                    r_streak += 1
                    current_state = "RECOVERING" if r_streak < 2 else "NORMAL"
                    if r_streak >= 2:
                        p_streak = 0
                else:
                    r_streak += 1
                    current_state = "NORMAL"

        shadow_states.append({
            "state_key": f"EARLY_{win_m}M|{scope}|{eid}|failure_rate",
            "entity_type": scope,
            "entity_id": eid,
            "metric": f"early_{win_m}m_failure_rate",
            "evaluation_version": "early_1m_5m_15m_v1",
            "last_evaluation_id": f"rev:{last_obs.revision}",
            "state": current_state,
            "persistence_streak": p_streak,
            "recovery_streak": r_streak,
            "bucket_time": last_obs.window_start,
        })

    eval_finished = datetime.now(timezone.utc)
    return {
        "accepted_cdrs": accepted,
        "window_counts": window_counts,
        "shadow_states": shadow_states,
        "shadow_alerts": shadow_alerts,
        "eval_started_at": eval_started,
        "eval_finished_at": eval_finished,
        "eval_duration_ms": round((eval_finished - eval_started).total_seconds() * 1000.0, 2),
    }


def evaluate_live_ad2_and_hst(bucket_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Run live AD2_DYNAMIC and HST_RUNTIME_SHADOW prequentially on 15m buckets (SHADOW_ONLY)."""
    eval_started = datetime.now(timezone.utc)
    ordered = sorted(
        [r for r in bucket_rows if not r.get("is_imputed") and int(r.get("calls_total") or 0) > 0],
        key=lambda r: _utc(r["bucket_time"]),
    )
    if not ordered:
        return {"ad2_alerts": [], "hst_alerts": [], "ad2_state": None, "hst_state": None}

    # 1. AD2_DYNAMIC (leak-free prequential per-hour temporal baseline)
    # Scores each bucket strictly against PRIOR healthy buckets of the same hour
    # so an extreme outlier never inflates its own stddev (no masking effect).
    ad2_alerts: list[dict[str, Any]] = []
    ad2_streak = 0
    prior_by_hour: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in ordered:
        bt = _utc(r["bucket_time"])
        tot = int(r["calls_total"])
        fail = int(r["calls_failed"])
        rate = fail / max(tot, 1)
        history = prior_by_hour[bt.hour]
        if len(history) >= 3:
            tb = build_temporal_baseline(history, min_samples=3)
            by_hour = tb.get("hour_of_day", {})
            h_entry = by_hour.get(str(bt.hour)) or by_hour.get(bt.hour) or {}
            prof = h_entry.get("volume", {})
            fr_prof = h_entry.get("failure_rate", {})
            if prof.get("status") == "SUFFICIENT":
                mu_c = float(prof["mean"])
                sd_c = max(float(prof.get("stddev") or 0.0), 15.0)
                mu_f = float(fr_prof.get("mean") or 0.02)
                sd_f = max(float(fr_prof.get("stddev") or 0.01), 0.015)

                z_vol = (tot - mu_c) / sd_c
                z_err = (rate - mu_f) / sd_f
                if abs(z_vol) >= 2.5 or (fail >= 10 and z_err >= 3.0):
                    ad2_streak += 1
                    reason = f"z_err={z_err:.1f}" if z_err >= 3.0 else f"z_vol={z_vol:.1f}"
                    ad2_alerts.append({
                        "alert_key": f"AD2_DYNAMIC|SYSTEM|{bt.strftime('%Y-%m-%dT%H:%M:%SZ')}",
                        "entity_type": "SYSTEM",
                        "entity_id": f"HOUR_{bt.hour:02d}",
                        "metric": "ad2_dynamic_zscore",
                        "error_signature": f"AD2_DYNAMIC ({reason}, {fail}/{tot})",
                        "candidate_id": "AD2_DYNAMIC",
                        "state": "OPEN" if r is ordered[-1] else "RESOLVED",
                        "first_detected_at": bt,
                        "last_observed_at": bt + timedelta(minutes=15),
                        "recovered_at": None if r is ordered[-1] else bt + timedelta(minutes=15),
                    })
                    # Do NOT contaminate healthy rolling baseline with extreme SIP outages
                    if rate < 0.15:
                        history.append({"start_time": bt, "calls_total": tot, "technical_failures": fail, "failure_rate": rate})
                    continue
                else:
                    ad2_streak = 0
        history.append({"start_time": bt, "calls_total": tot, "technical_failures": fail, "failure_rate": rate})

    # 2. HST_RUNTIME_SHADOW (prequential score-then-update Half-Space Trees)
    # In ws4_3_hst_offline.HalfSpaceTree, an out-of-distribution point isolates
    # early on an empty child of a high-mass upper node, producing a score
    # sharply BELOW the rolling distribution of prior normal HST scores.
    hst = HSTEnsemble(dimensions=5, trees=25, depth=10, seed=42)
    hst_alerts: list[dict[str, Any]] = []
    hst_streak = 0
    prior_hst_scores: list[float] = []
    warmup = 5
    for idx, r in enumerate(ordered):
        bt = _utc(r["bucket_time"])
        tot = int(r["calls_total"])
        fail = int(r["calls_failed"])
        conn = int(r.get("calls_connected") or 0)
        avg_d = float(r.get("avg_duration") or 0.0)
        vec = [
            min(tot / 1000.0, 2.0),
            fail / max(tot, 1),
            conn / max(tot, 1),
            min(avg_d / 180.0, 2.0),
            bt.hour / 24.0,
        ]
        if idx < warmup:
            hst.update(vec)
            continue
        score = hst.score_then_update(vec)
        is_hst_anom = False
        if len(prior_hst_scores) >= 3:
            win_scores = prior_hst_scores[-40:]
            mu_s = sum(win_scores) / len(win_scores)
            var_s = sum((x - mu_s) ** 2 for x in win_scores) / len(win_scores)
            sd_s = max(var_s ** 0.5, 0.012)
            # Flag sharp downward drop (early high-mass isolation) or extreme spike
            drop_z = (mu_s - score) / sd_s
            is_hst_anom = drop_z >= 2.2 or score < min(win_scores) * 0.85
        if is_hst_anom:
            hst_streak += 1
            hst_alerts.append({
                "alert_key": f"HST_SHADOW|SYSTEM|{bt.strftime('%Y-%m-%dT%H:%M:%SZ')}",
                "entity_type": "SYSTEM",
                "entity_id": f"HOUR_{bt.hour:02d}",
                "metric": "hst_prequential_score",
                "error_signature": f"HST_SCORE={score:.3f} ({fail}/{tot}, acd={avg_d:.1f}s)",
                "candidate_id": "HST_RUNTIME_SHADOW",
                "state": "OPEN" if r is ordered[-1] else "RESOLVED",
                "first_detected_at": bt,
                "last_observed_at": bt + timedelta(minutes=15),
                "recovered_at": None if r is ordered[-1] else bt + timedelta(minutes=15),
            })
        else:
            hst_streak = 0
            prior_hst_scores.append(score)

    last_bt = _utc(ordered[-1]["bucket_time"])
    eval_finished = datetime.now(timezone.utc)
    return {
        "ad2_alerts": ad2_alerts,
        "hst_alerts": hst_alerts,
        "ad2_state": {
            "state_key": "AD2_DYNAMIC|SYSTEM|ALL|zscore",
            "entity_type": "SYSTEM",
            "entity_id": "SYSTEM",
            "metric": "ad2_dynamic_zscore",
            "evaluation_version": "ad2.temporal.v1",
            "last_evaluation_id": f"buckets:{len(ordered)}",
            "state": "CONFIRMED_SHADOW" if ad2_streak > 0 else "NORMAL",
            "persistence_streak": ad2_streak,
            "recovery_streak": 0 if ad2_streak > 0 else 1,
            "bucket_time": last_bt,
        },
        "hst_state": {
            "state_key": "HST_RUNTIME_SHADOW|SYSTEM|ALL|prequential",
            "entity_type": "SYSTEM",
            "entity_id": "SYSTEM",
            "metric": "hst_prequential_score",
            "evaluation_version": "ws4.3.hst.shadow.v1",
            "last_evaluation_id": f"buckets:{len(ordered)}",
            "state": "CONFIRMED_SHADOW" if hst_streak > 0 else "NORMAL",
            "persistence_streak": hst_streak,
            "recovery_streak": 0 if hst_streak > 0 else 1,
            "bucket_time": last_bt,
        },
        "eval_started_at": eval_started,
        "eval_finished_at": eval_finished,
    }


def persist_shadow_observations_pg(
    conn,
    *,
    early_result: Mapping[str, Any],
    shadow_ml_result: Mapping[str, Any],
    latest_event_time: datetime | None = None,
) -> dict[str, int]:
    """Persist 1m/5m/15m early shadow, AD2, HST, and latency telemetry into PG 008 tables."""
    states = list(early_result.get("shadow_states", []))
    if shadow_ml_result.get("ad2_state"):
        states.append(shadow_ml_result["ad2_state"])
    if shadow_ml_result.get("hst_state"):
        states.append(shadow_ml_result["hst_state"])

    alerts = (
        list(early_result.get("shadow_alerts", []))
        + list(shadow_ml_result.get("ad2_alerts", []))
        + list(shadow_ml_result.get("hst_alerts", []))
    )

    now_utc = datetime.now(timezone.utc)
    eval_start = early_result.get("eval_started_at") or now_utc
    eval_end = shadow_ml_result.get("eval_finished_at") or early_result.get("eval_finished_at") or now_utc
    evt_t = _utc(latest_event_time) if latest_event_time else eval_start

    with conn.cursor() as cur:
        for st in states:
            cur.execute(
                """
                INSERT INTO public.detection_shadow_state
                    (state_key, entity_type, entity_id, metric, evaluation_version,
                     last_evaluation_id, state, persistence_streak, recovery_streak, bucket_time, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
                ON CONFLICT (state_key) DO UPDATE SET
                    last_evaluation_id = EXCLUDED.last_evaluation_id,
                    state = EXCLUDED.state,
                    persistence_streak = EXCLUDED.persistence_streak,
                    recovery_streak = EXCLUDED.recovery_streak,
                    bucket_time = EXCLUDED.bucket_time,
                    updated_at = now()
                """,
                (
                    st["state_key"][:255],
                    st["entity_type"][:20],
                    (st.get("entity_id") or "")[:150],
                    st["metric"][:100],
                    st["evaluation_version"][:50],
                    (st.get("last_evaluation_id") or "")[:255],
                    st["state"][:40],
                    int(st.get("persistence_streak") or 0),
                    int(st.get("recovery_streak") or 0),
                    st.get("bucket_time"),
                ),
            )

        for al in alerts:
            cur.execute(
                """
                INSERT INTO public.detection_shadow_alerts
                    (alert_key, entity_type, entity_id, metric, error_signature,
                     candidate_id, state, first_detected_at, last_observed_at, recovered_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (alert_key) DO UPDATE SET
                    error_signature = EXCLUDED.error_signature,
                    state = EXCLUDED.state,
                    last_observed_at = EXCLUDED.last_observed_at,
                    recovered_at = EXCLUDED.recovered_at
                """,
                (
                    al["alert_key"][:255],
                    al["entity_type"][:20],
                    (al.get("entity_id") or "")[:150],
                    al["metric"][:100],
                    (al.get("error_signature") or "")[:150],
                    (al.get("candidate_id") or "")[:200],
                    al["state"][:30],
                    al["first_detected_at"],
                    al["last_observed_at"],
                    al.get("recovered_at"),
                ),
            )

        cur.execute(
            """
            INSERT INTO public.detection_latency_samples
                (candidate_id, alert_key, event_time, received_at, processed_at,
                 aggregation_completed_at, detection_evaluation_at, alert_created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (candidate_id, detection_evaluation_at) DO NOTHING
            """,
            (
                "EARLY_1M_5M_15M_SHADOW",
                alerts[-1]["alert_key"][:255] if alerts else None,
                evt_t,
                eval_start,
                eval_start,
                eval_start,
                eval_end,
                eval_end if alerts else None,
            ),
        )
    conn.commit()
    return {
        "states_persisted": len(states),
        "alerts_persisted": len(alerts),
        "early_alerts": len(early_result.get("shadow_alerts", [])),
        "ad2_alerts": len(shadow_ml_result.get("ad2_alerts", [])),
        "hst_alerts": len(shadow_ml_result.get("hst_alerts", [])),
    }
