"""End-to-end shadow evaluation of time-slot-conditioned ADWIN, Learning Controller,
and per-hour baseline adaptation for SCC Outbound.

Scenarios tested chronologically across 4 simulated workweeks (20 workdays):
1. Normal diurnal schedule (10:00 Golden Hour ~350, 12:00 lunch ~80, 14:00 ~200, 15:00 ~220):
   verifies zero false drift caused by normal hour-to-hour seasonality.
2. Short lunch outage at 12:00 (1 day spike + 503 failure burst):
   verifies confirmed anomalies are excluded and Learning Controller suppresses updates.
3. Healthy campaign expansion at 14:00 (200 -> 380 calls for 6 consecutive workdays,
   healthy connection rate ~0.72, low failure rate ~0.015, avg duration ~65s):
   verifies ADWIN localizes drift to hour=14 only, Learning Controller recommends review,
   and shadow candidate updates ONLY hour=14 while reducing holdout false alarms.
4. Prolonged unhealthy stuck-bot surge at 15:00 (duration drops to ~3s for 5 days):
   verifies ADWIN detects shift, but Learning Controller forces SUPPRESS_UPDATE due to
   unhealthy call outcomes.
"""
from __future__ import annotations

import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from anomaly_detection_python.adwin_drift import TimeConditionedADWIN
from anomaly_detection_python.learning_controller import assess_slot_adaptation
from anomaly_detection_python.model_adaptation import (
    build_time_slot_candidate,
    evaluate_time_slot_candidate,
)


HOURS = (10, 12, 14, 15)
PARENT_HOUR_PROFILES = {
    "10": {"mean": 350.0, "stddev": 22.0},
    "12": {"mean": 80.0, "stddev": 12.0},
    "14": {"mean": 200.0, "stddev": 18.0},
    "15": {"mean": 220.0, "stddev": 18.0},
}


def _workdays(start: datetime, count: int) -> list[datetime]:
    days: list[datetime] = []
    cur = start
    while len(days) < count:
        if cur.weekday() < 5:
            days.append(cur)
        cur += timedelta(days=1)
    return days


def generate_stream(seed: int = 20261227) -> tuple[list[dict], list[dict]]:
    """Generate 16 adaptation-phase workdays + 4 independent holdout workdays."""
    rng = random.Random(seed)
    all_days = _workdays(datetime(2027, 3, 1, tzinfo=timezone.utc), 20)
    stream_days = all_days[:16]
    holdout_days = all_days[16:]

    stream_rows: list[dict] = []
    for day_idx, day in enumerate(stream_days):
        for hour in HOURS:
            base_mu = PARENT_HOUR_PROFILES[str(hour)]["mean"]
            for quarter in (0, 15, 30, 45):
                bt = day.replace(hour=hour, minute=quarter, second=0)
                calls = max(10.0, rng.gauss(base_mu, 10.0))
                fail_rate = max(0.0, rng.gauss(0.015, 0.004))
                conn_rate = min(0.95, max(0.55, rng.gauss(0.72, 0.03)))
                duration = max(25.0, rng.gauss(65.0, 5.0))
                confirmed_anomaly = False
                regime = "normal_diurnal"

                # Scenario 2: Short lunch outage on day 5 at 12:00.
                if day_idx == 5 and hour == 12 and quarter in (15, 30):
                    calls = 360.0
                    fail_rate = 0.42
                    conn_rate = 0.25
                    duration = 4.0
                    confirmed_anomaly = True
                    regime = "short_lunch_outage"

                # Scenario 3: Healthy campaign expansion at 14:00 from day 10..15.
                if day_idx >= 10 and hour == 14:
                    calls = max(50.0, rng.gauss(380.0, 14.0))
                    fail_rate = max(0.0, rng.gauss(0.016, 0.004))
                    conn_rate = min(0.95, max(0.60, rng.gauss(0.74, 0.03)))
                    duration = max(30.0, rng.gauss(68.0, 5.0))
                    regime = "healthy_campaign_shift_h14"

                # Scenario 4: Prolonged unhealthy stuck-bot surge at 15:00 from day 11..15.
                if day_idx >= 11 and hour == 15:
                    calls = max(50.0, rng.gauss(340.0, 12.0))
                    fail_rate = max(0.0, rng.gauss(0.02, 0.005))
                    conn_rate = min(0.90, max(0.20, rng.gauss(0.32, 0.04)))
                    duration = max(1.5, rng.gauss(3.0, 0.5))
                    regime = "unhealthy_stuck_bot_h15"

                stream_rows.append({
                    "bucket_time": bt.isoformat(),
                    "scope": "SYSTEM",
                    "entity_id": "SYSTEM",
                    "hour": hour,
                    "day_of_week": bt.weekday(),
                    "total_calls": round(calls, 2),
                    "technical_failure_rate": round(fail_rate, 6),
                    "connection_rate": round(conn_rate, 6),
                    "avg_duration_seconds": round(duration, 2),
                    "confirmed_anomaly": confirmed_anomaly,
                    "label_status": "CONFIRMED" if confirmed_anomaly else "UNREVIEWED",
                    "regime": regime,
                })

    # Independent labeled holdout (days 16..19):
    # - hour 14 stays in the new healthy 380-call regime (label=False), plus 2 real 503 outages (label=True)
    # - hour 12 stays at 80 calls (label=False), plus 2 real lunch spikes (label=True)
    # - hour 10 & 15 stay normal (label=False), plus 2 real stuck-bot buckets at 15:00 (label=True)
    holdout_rows: list[dict] = []
    for h_idx, day in enumerate(holdout_days):
        for hour in HOURS:
            base_mu = 380.0 if hour == 14 else PARENT_HOUR_PROFILES[str(hour)]["mean"]
            for quarter in (0, 15, 30, 45):
                bt = day.replace(hour=hour, minute=quarter, second=0)
                calls = max(10.0, rng.gauss(base_mu, 10.0))
                fail_rate = max(0.0, rng.gauss(0.015, 0.004))
                conn_rate = min(0.95, max(0.55, rng.gauss(0.72, 0.03)))
                duration = max(25.0, rng.gauss(65.0, 5.0))
                is_anom = False

                if h_idx == 1 and hour == 14 and quarter in (15, 30):
                    fail_rate = 0.35
                    is_anom = True
                elif h_idx == 2 and hour == 12 and quarter in (0, 15):
                    calls = 310.0
                    is_anom = True
                elif h_idx == 3 and hour == 15 and quarter in (30, 45):
                    duration = 3.0
                    is_anom = True

                holdout_rows.append({
                    "bucket_time": bt.isoformat(),
                    "hour": hour,
                    "day_of_week": bt.weekday(),
                    "total_calls": round(calls, 2),
                    "technical_failure_rate": round(fail_rate, 6),
                    "connection_rate": round(conn_rate, 6),
                    "avg_duration_seconds": round(duration, 2),
                    "label": is_anom,
                })

    return stream_rows, holdout_rows


def main(output: str = "p1_8_evidence/ad5_time_slot_adaptation_eval.json") -> dict:
    stream_rows, holdout_rows = generate_stream()
    adwin = TimeConditionedADWIN(delta=0.05, min_subwindow=5)
    drift_outputs = adwin.evaluate_rows(stream_rows)
    slot_summary = adwin.slot_summary()

    controller_decisions: dict[str, dict] = {}
    approved_post_drift: dict[int, list[dict]] = {}

    for hour in HOURS:
        slot_drift = [row for row in drift_outputs if row["hour"] == hour]
        # Post-drift outcome window: last 6 calendar days observed for this hour.
        hour_rows = [row for row in stream_rows if row["hour"] == hour and not row["confirmed_anomaly"]]
        recent_days = sorted({row["bucket_time"][:10] for row in hour_rows})[-6:]
        post_outcomes = [row for row in hour_rows if row["bucket_time"][:10] in recent_days]

        decision = assess_slot_adaptation(
            slot_drift,
            post_outcomes,
            hour=hour,
            min_sustained_days=3,
        )
        controller_decisions[f"h{hour:02d}"] = decision
        if decision["action"] == "RECOMMEND_REVIEW":
            approved_post_drift[hour] = post_outcomes

    candidate = build_time_slot_candidate(
        PARENT_HOUR_PROFILES,
        approved_post_drift,
        parent_version="baseline_v1",
        candidate_version="baseline_v2_shadow",
    )
    holdout_eval = evaluate_time_slot_candidate(
        candidate,
        PARENT_HOUR_PROFILES,
        holdout_rows,
        controller_action="RECOMMEND_REVIEW" if approved_post_drift else "SUPPRESS_UPDATE",
    )

    report = {
        "protocol": "ad5.time_slot_adaptation.v1",
        "mode": "OFFLINE_SHADOW_ONLY",
        "stream_rows": len(stream_rows),
        "holdout_rows": len(holdout_rows),
        "slot_drift_summary": slot_summary,
        "controller_decisions": controller_decisions,
        "candidate_hour_profiles": candidate.hour_profiles,
        "holdout_evaluation": holdout_eval,
        "promotion_allowed": False,
        "model_update": False,
        "threshold_update": False,
        "limitations": [
            "Simulated diurnal/regime-shift fixture; production promotion requires reviewed real-world labels.",
            "Shadow candidate never mutates production thresholds automatically.",
        ],
    }

    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    result = main()
    print(json.dumps({
        "protocol": result["protocol"],
        "adapted_hours": result["holdout_evaluation"]["adapted_hours"],
        "unchanged_hours": result["holdout_evaluation"]["unchanged_hours"],
        "controller_actions": {k: v["action"] for k, v in result["controller_decisions"].items()},
        "current_f1": result["holdout_evaluation"]["current"]["f1"],
        "candidate_f1": result["holdout_evaluation"]["candidate"]["f1"],
        "current_fp_per_day": result["holdout_evaluation"]["current"]["false_alarms_per_day"],
        "candidate_fp_per_day": result["holdout_evaluation"]["candidate"]["false_alarms_per_day"],
        "recommendation": result["holdout_evaluation"]["recommendation"],
    }, indent=2))
