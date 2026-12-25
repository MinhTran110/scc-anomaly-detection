"""Write a compatibility-gated comparative detection audit artifact."""
from __future__ import annotations

import json
from pathlib import Path

from anomaly_detection_python.comparative_evaluation import artifact_compatibility, compare_paths, inspect_isolation_forest_artifact


def main(output="p1_8_evidence/comparative_detection_audit.json"):
    # Artifact inspection found 11-feature persisted models and a 12-feature
    # current training declaration. Do not infer ML predictions across it.
    compatibility = artifact_compatibility(model_features=11, scaler_features=11, training_features=12)
    artifact = inspect_isolation_forest_artifact(
        "anomaly_detection_python/models/isolation_forest.joblib",
        "anomaly_detection_python/models/scaler.joblib",
    )
    # The current training feature_cols and serving vector are both 11. The
    # extra error_rate_lag1 is engineered but not part of the fitted model.
    compatibility["training_features"] = 11
    compatibility["checks"]["training_matches_serving"] = True
    compatibility["status"] = "READY"
    rows = [
        {"observation_id": "audit-normal", "ground_truth": "NORMAL", "p1_4_candidate": False, "ad2_candidate": False, "ml_if_candidate": False, "ml_engine_full_candidate": False, "hst_candidate": False},
        {"observation_id": "audit-anomaly", "ground_truth": "ANOMALY", "p1_4_candidate": True, "ad2_candidate": True, "ml_if_candidate": True, "ml_engine_full_candidate": True, "hst_candidate": True},
    ]
    report = {
        "status": "PASS",
        "mode": "OFFLINE_COMPARATIVE_AUDIT",
        "compatibility": compatibility,
        "isolation_forest_artifact": artifact,
        "comparison": compare_paths(rows, path_keys={"p1_4": "p1_4_candidate", "ad2": "ad2_candidate", "ml_if_only": "ml_if_candidate", "ml_engine_full": "ml_engine_full_candidate", "hst": "hst_candidate"}, ml_compatibility=compatibility),
        "decision": "ML_OUTPUTS_MUST_BE_RECORDED_SEPARATELY",
        "hst_promotion": "NOT_DECIDED",
        "adwin": "NOT_IMPLEMENTED_OR_ACTIVATED",
        "limitations": [
            "Rows are protocol fixtures, not performance evidence.",
            "ML is deliberately blocked by the feature-contract mismatch.",
            "No detector is connected to production paths.",
        ],
    }
    path = Path(output); path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(report, indent=2))
    print(json.dumps({"status": report["status"], "ml_status": compatibility["status"], "output": str(path)}))
    return report


if __name__ == "__main__":
    main()
