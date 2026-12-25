"""Export real statistical baseline observations from the frozen SQL dataset.

This applies existing repository statistical rules to real WS4.2 observations;
it does not synthesize labels or use benchmark summary files.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def wilson_lower(successes: int, trials: int, z: float = 1.96):
    if trials <= 0:
        return None
    p = successes / trials; z2 = z * z; den = 1 + z2 / trials
    center = (p + z2 / (2 * trials)) / den
    spread = z * math.sqrt((p * (1 - p) / trials) + z2 / (4 * trials * trials)) / den
    return max(0.0, center - spread)


def baseline(row: dict, dataset_id: str) -> dict:
    f = row["features"]; total = int(f["total_calls"]); failed = int(f["technical_failures"])
    threshold = 0.08 if total <= 0 else max(0.08, min(0.40, 0.05 + 1.96 * math.sqrt(0.05 * 0.95 / max(total, 1))))
    profile = {"mu": 0.0, "sd": 1.0}
    # The frozen SQL snapshot has event-time and metric provenance; the score
    # is computed from those real observations, not from a fixture.
    if row["entity_type"] == "SYSTEM":
        hour = int(row["window_start"][11:13]); profile = row.get("hourly_profile", profile)
        zscore = (total - profile["mu"]) / profile["sd"] if profile["sd"] else 0.0
        candidate = (failed / total >= threshold if total else False) or (zscore >= 2.5 and total >= 500)
        score = zscore
        result = {"zscore": zscore, "dynamic_threshold": threshold, "candidate_status": "CANDIDATE" if candidate else "OBSERVED_NORMAL", "hour": hour}
    else:
        lower = wilson_lower(failed, total)
        result = {"wilson_lower_bound": lower, "candidate_status": "INSUFFICIENT_SAMPLE" if total < 20 or failed < 5 else "OBSERVED_NORMAL"}
        score = lower
    return {"observation_id": row["observation_id"], "entity_type": row["entity_type"], "entity_id": row["entity_id"], "window_start": row["window_start"], "window_end": row["window_end"], "window_size_minutes": row["window_size_minutes"], "dataset_id": dataset_id, "feature_schema_version": row["feature_schema_version"], "source_reference": row["source_reference"], "baseline_score": score, "statistical_result": result, "baseline_version": "ws4.3.real-statistical.v1"}


def main():
    parser = argparse.ArgumentParser(); parser.add_argument("--dataset", required=True); parser.add_argument("--dataset-manifest", required=True); parser.add_argument("--output", required=True); args = parser.parse_args()
    manifest = json.loads(Path(args.dataset_manifest).read_text()); dataset_id = manifest["dataset_id"]
    rows = [json.loads(line) for line in Path(args.dataset).read_text().splitlines() if line.strip()]
    output = [baseline(row, dataset_id) for row in rows]
    Path(args.output).write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in output))
    print(json.dumps({"rows": len(output), "dataset_id": dataset_id, "baseline_version": "ws4.3.real-statistical.v1"}, sort_keys=True))


if __name__ == "__main__": main()
