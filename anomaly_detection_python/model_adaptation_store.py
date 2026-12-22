"""Persistence contract for AD-5 shadow candidates and evaluations."""
from __future__ import annotations

import json

UPSERT_MODEL_ADAPTATION = """
INSERT INTO public.model_adaptation_state
 (candidate_id, parent_model, algorithm, feature_name, window_size,
  adaptation_window_start, adaptation_window_end, controller_action,
  evaluation_status, recommendation, accepted, model_update, threshold_update,
  candidate_payload, evaluation_payload, provenance, updated_at)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,now())
ON CONFLICT (candidate_id) DO UPDATE SET
 evaluation_status=EXCLUDED.evaluation_status,
 recommendation=EXCLUDED.recommendation,
 accepted=EXCLUDED.accepted,
 model_update=EXCLUDED.model_update,
 threshold_update=EXCLUDED.threshold_update,
 candidate_payload=EXCLUDED.candidate_payload,
 evaluation_payload=EXCLUDED.evaluation_payload,
 provenance=EXCLUDED.provenance,
 updated_at=now()
"""


def adaptation_values(candidate, *, controller_action: str, evaluation=None, status: str = "EVALUATION_PENDING", provenance=None):
    candidate_payload = json.dumps(candidate.__dict__, default=str)
    evaluation_payload = json.dumps(evaluation.to_dict() if evaluation else {}, default=str)
    recommendation = evaluation.recommendation if evaluation else None
    return (
        candidate.candidate_id, candidate.parent_model, candidate.algorithm,
        candidate.feature, candidate.window_size, None, None,
        controller_action, status, recommendation, False, False, False,
        candidate_payload, evaluation_payload, json.dumps(provenance or {}, default=str),
    )
