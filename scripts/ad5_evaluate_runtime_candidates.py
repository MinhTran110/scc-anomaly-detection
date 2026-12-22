"""Evaluate persisted AD-5 candidates on an independent controlled holdout.

This is an offline/shadow review step. It never sets accepted/model_update or
threshold_update to true.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

# A script executed as ``python scripts/<name>.py`` gets ``scripts/`` as its
# first import path. Add the repository root explicitly for the container
# runtime; module execution and host test imports remain unchanged.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from anomaly_detection_python.model_adaptation import AdaptationCandidate, evaluate_candidate


def current_p1_4_reference(row: dict) -> bool:
    """Reference behavior used for this controlled scenario, not a new model."""
    return (
        float(row.get("technical_failure_rate", 0.0)) >= 0.30
        or float(row.get("calls_total", 0.0)) >= 550
    )


def run() -> list[dict]:
    import psycopg2

    conn = psycopg2.connect(
        host=os.getenv("DB_HOST", "db"), port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "scc_ad5_controlled"),
        user=os.getenv("DB_USER", "postgres"), password=os.getenv("DB_PASSWORD", "postgrespassword"),
    )
    results = []
    with conn, conn.cursor() as cur:
        cur.execute("""
            SELECT bucket_time, calls_total, calls_failed, avg_duration
            FROM public.call_timeseries ORDER BY bucket_time
        """)
        raw = cur.fetchall()
        rows = [{
            "bucket_time": bucket.isoformat(),
            "total_calls": total,
            "calls_total": total,
            "technical_failure_rate": failed / total if total else 0.0,
            "avg_duration_seconds": float(duration),
            # Independent scenario ground truth: the second half was seeded as drift.
            "label": bucket >= datetime(2027, 4, 1, 11, 30),
        } for bucket, total, failed, duration in raw]
        cur.execute("SELECT candidate_id,parent_model,algorithm,feature_name,window_size,candidate_payload FROM public.model_adaptation_state")
        candidates = cur.fetchall()
        for candidate_id, parent, algorithm, feature, window_size, payload in candidates:
            candidate = AdaptationCandidate(
                candidate_id=candidate_id, parent_model=parent, algorithm=algorithm,
                feature=feature, window_size=window_size, mean=float(payload["mean"]),
                stddev=float(payload["stddev"]), created_at=payload["created_at"],
            )
            evaluation = evaluate_candidate(
                candidate, rows, current_predictor=current_p1_4_reference,
                controller_action="RECOMMEND_REVIEW",
            )
            payload_json = json.dumps(evaluation.to_dict(), default=str)
            cur.execute("""
                UPDATE public.model_adaptation_state
                SET evaluation_status='EVALUATED', recommendation=%s,
                    accepted=false, model_update=false, threshold_update=false,
                    evaluation_payload=%s::jsonb,
                    provenance=provenance || %s::jsonb, updated_at=now()
                WHERE candidate_id=%s
            """, (
                evaluation.recommendation, payload_json,
                json.dumps({"labels_available": True, "label_source": "controlled_scenario_ground_truth", "mode": "SHADOW_ONLY"}),
                candidate_id,
            ))
            results.append(evaluation.to_dict())
    return results


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, default=str))
