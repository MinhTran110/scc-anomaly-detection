"""WS4.2 reproducible offline dataset/evaluation foundation.

This module is intentionally dependency-free and operates on the validated
WS4.1 JSONL snapshot.  It does not train or score a model and never writes to
PostgreSQL.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

DATASET_VERSION = "ws4.2.dataset.v1"
PROTOCOL_VERSION = "ws4.2.eval.v1"


def _time(row: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(row["window_start"].replace("Z", "+00:00")).astimezone(timezone.utc)


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def eligibility(row: dict[str, Any]) -> tuple[bool, str | None]:
    quality = row.get("data_quality", {})
    if quality.get("coverage_status") in {"MISSING", "INSUFFICIENT_COVERAGE"}:
        return False, "missing_or_insufficient_coverage"
    if quality.get("is_imputed"):
        return False, "imputed"
    if quality.get("excluded_invalid_rows", 0):
        return False, "invalid_rows"
    if quality.get("sample_status") in {"INSUFFICIENT_SAMPLE", "UNKNOWN"}:
        return False, "insufficient_sample"
    if not row.get("source_reference") or not row.get("feature_schema_version"):
        return False, "missing_provenance"
    features = row.get("features", {})
    if any(value is not None and isinstance(value, (int, float)) and value < 0 for value in features.values()):
        return False, "negative_feature"
    return True, None


def generate_dataset(observations: Iterable[dict[str, Any]], *, source_snapshot: str, config: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows = sorted((copy.deepcopy(row) for row in observations), key=lambda row: (row["entity_type"], row["entity_id"], row["window_start"], row["observation_id"]))
    eligible, excluded = [], []
    for row in rows:
        ok, reason = eligibility(row)
        if ok:
            row["dataset_version"] = DATASET_VERSION
            row["dataset_source_snapshot"] = source_snapshot
            eligible.append(row)
        else:
            excluded.append({"observation_id": row.get("observation_id"), "entity_type": row.get("entity_type"), "entity_id": row.get("entity_id"), "window_start": row.get("window_start"), "reason": reason})
    dataset_id = _digest({"source_snapshot": source_snapshot, "config": config, "rows": [row["observation_id"] for row in eligible]})
    for row in eligible:
        row["dataset_id"] = dataset_id
    manifest = {"dataset_id": dataset_id, "dataset_version": DATASET_VERSION, "feature_schema_version": sorted({row["feature_schema_version"] for row in eligible}), "source_snapshot": source_snapshot, "generation_config": config, "input_count": len(rows), "eligible_count": len(eligible), "excluded_count": len(excluded), "excluded_by_reason": dict(Counter(item["reason"] for item in excluded)), "entity_counts": dict(Counter(f"{row['entity_type']}:{row['entity_id']}" for row in eligible)), "time_start": min((row["window_start"] for row in eligible), default=None), "time_end": max((row["window_end"] for row in eligible), default=None), "reproducibility_hash": _digest(eligible)}
    return eligible, {"manifest": manifest, "exclusions": excluded}


def temporal_split(rows: list[dict[str, Any]], *, train_ratio=.6, validation_ratio=.2) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[(row["entity_type"], row["entity_id"])].append(row)
    output = {"train": [], "validation": [], "test": []}
    for values in grouped.values():
        values.sort(key=lambda row: row["window_start"])
        n = len(values); train_end = int(n * train_ratio); validation_end = train_end + int(n * validation_ratio)
        if n and train_end == 0: train_end = 1
        if validation_end <= train_end and n > train_end: validation_end = train_end + 1
        output["train"].extend(values[:train_end]); output["validation"].extend(values[train_end:validation_end]); output["test"].extend(values[validation_end:])
    return output


def split_manifest(splits: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    result = {}
    for name, rows in splits.items():
        ordered = sorted(rows, key=lambda row: row["window_start"])
        result[name] = {"count": len(rows), "start": ordered[0]["window_start"] if ordered else None, "end": ordered[-1]["window_end"] if ordered else None, "entities": dict(Counter(f"{r['entity_type']}:{r['entity_id']}" for r in rows))}
    errors = []
    for key in {(r["entity_type"], r["entity_id"]) for rows in splits.values() for r in rows}:
        ends = {name: max((_time(r) for r in rows if (r["entity_type"], r["entity_id"]) == key), default=None) for name, rows in splits.items()}
        starts = {name: min((_time(r) for r in rows if (r["entity_type"], r["entity_id"]) == key), default=None) for name, rows in splits.items()}
        if ends["train"] and starts["validation"] and ends["train"] >= starts["validation"]: errors.append(f"train_validation_overlap:{key}")
        if ends["validation"] and starts["test"] and ends["validation"] >= starts["test"]: errors.append(f"validation_test_overlap:{key}")
    result["leakage_errors"] = errors; result["pass"] = not errors
    return result


def ground_truth_record(observation_id: str, entity_type: str, entity_id: str, label: str, evidence_source: str, *, confidence: float | None = None, label_version="ws4.2.gt.v1", reviewer="unverified") -> dict[str, Any]:
    if label not in {"NORMAL", "ANOMALY", "UNKNOWN", "REVIEW_REQUIRED"}: raise ValueError("unsupported label")
    return {"label_id": _digest([observation_id, label, evidence_source, label_version, reviewer]), "observation_id": observation_id, "entity_type": entity_type, "entity_id": entity_id, "label": label, "evidence_source": evidence_source, "reviewer": reviewer, "confidence": confidence, "verification_status": "VERIFIED" if reviewer != "unverified" else "UNVERIFIED", "created_at": datetime.now(timezone.utc).isoformat(), "label_version": label_version}


def validate_ground_truth(labels: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[str, set[str]] = defaultdict(set)
    for label in labels: grouped[label["observation_id"]].add(label["label"])
    conflicts = sorted(key for key, values in grouped.items() if len(values) > 1)
    return {"records": len(labels), "unknown": sum(x["label"] == "UNKNOWN" for x in labels), "review_required": sum(x["label"] == "REVIEW_REQUIRED" for x in labels), "conflicts": conflicts, "definitive_records": sum(x["label"] in {"NORMAL", "ANOMALY"} and x.get("verification_status") == "VERIFIED" for x in labels)}


def scenario(rows: list[dict[str, Any]], *, scenario_id: str, scenario_type: str, entity_type: str, entity_id: str, start: str, end: str, factor: float, seed: int = 0) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if scenario_type not in {"traffic_increase", "traffic_decrease", "failure_rate_increase", "duration_increase", "duration_decrease"}: raise ValueError("unsupported scenario")
    result = copy.deepcopy(rows); modified = []
    for row in result:
        if row["entity_type"] != entity_type or row["entity_id"] != entity_id or not (start <= row["window_start"] < end): continue
        features = row["features"]; changed = []
        if scenario_type.startswith("traffic_"): features["total_calls"] = round(features["total_calls"] * factor); changed.append("total_calls")
        elif scenario_type == "failure_rate_increase": features["technical_failure_rate"] = min(1.0, (features["technical_failure_rate"] or 0) * factor); changed.append("technical_failure_rate")
        else: features["avg_duration_seconds"] = round((features["avg_duration_seconds"] or 0) * factor, 2); changed.append("avg_duration_seconds")
        if changed: modified.append({"observation_id": row["observation_id"], "features": changed})
    manifest = {"scenario_id": scenario_id, "scenario_type": scenario_type, "entity_type": entity_type, "entity_id": entity_id, "affected_start": start, "affected_end": end, "factor": factor, "seed": seed, "source_dataset_reference": _digest(rows), "scenario_version": "ws4.2.scenario.v1", "modified_count": len(modified), "modified": modified}
    return result, manifest


def confusion_metrics(actual: list[str], predicted: list[str]) -> dict[str, Any]:
    pairs = list(zip(actual, predicted)); tp=sum(a == "ANOMALY" and p == "ANOMALY" for a,p in pairs); fp=sum(a == "NORMAL" and p == "ANOMALY" for a,p in pairs); fn=sum(a == "ANOMALY" and p == "NORMAL" for a,p in pairs); tn=sum(a == "NORMAL" and p == "NORMAL" for a,p in pairs)
    precision = tp/(tp+fp) if tp+fp else None; recall=tp/(tp+fn) if tp+fn else None
    return {"tp":tp,"fp":fp,"fn":fn,"tn":tn,"precision":precision,"recall":recall,"f1":2*precision*recall/(precision+recall) if precision is not None and recall is not None and precision+recall else None,"false_positive_rate":fp/(fp+tn) if fp+tn else None,"coverage":len(pairs)}


def baseline_alignment(observations: list[dict[str, Any]], baseline: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"observation_id": row["observation_id"], "entity_type": row["entity_type"], "entity_id": row["entity_id"], "window_start": row["window_start"], "ground_truth": None, "statistical_result": baseline.get(row["observation_id"]), "alignment_status": "ALIGNED" if row["observation_id"] in baseline else "BASELINE_MISSING"} for row in observations]


def main() -> None:
    parser=argparse.ArgumentParser(); parser.add_argument("--snapshot",required=True); parser.add_argument("--output-dir",required=True); args=parser.parse_args()
    source=Path(args.snapshot); rows=[json.loads(line) for line in source.read_text().splitlines() if line.strip()]
    config={"eligibility":"observed_non_imputed_with_provenance", "primary_window_minutes":15, "split":{"train":0.6,"validation":0.2,"test":0.2}, "seed":0}
    eligible, reports=generate_dataset(rows,source_snapshot=str(source),config=config); splits=temporal_split(eligible); split_info=split_manifest(splits)
    out=Path(args.output_dir); out.mkdir(parents=True,exist_ok=True)
    (out/"dataset.jsonl").write_text("".join(json.dumps(r,sort_keys=True)+"\n" for r in eligible)); (out/"exclusions.jsonl").write_text("".join(json.dumps(r,sort_keys=True)+"\n" for r in reports["exclusions"]));
    manifest={**reports["manifest"],"protocol_version":PROTOCOL_VERSION,"splits":split_info,"ground_truth":{"trusted_historical_labels":False,"status":"UNAVAILABLE"}}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n"); print(json.dumps(manifest,sort_keys=True))


if __name__ == "__main__": main()
