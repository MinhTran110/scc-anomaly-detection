"""Offline, chronological HST experiment foundation.

This is an isolated research runner.  It consumes frozen WS4.2 JSONL only and
does not connect to Redis, Bytewax, PostgreSQL, Dashboard or alerting.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scripts.ws4_2_dataset_foundation import scenario

HST_VERSION = "ws4.3.hst.offline.v1"
OUTPUT_VERSION = "ws4.3.hst.output.v1"
FEATURE_ORDER = (
    "total_calls", "answered_calls", "connected_calls", "technical_failures", "business_failures",
    "unknown_results", "technical_failure_rate", "connection_rate",
    "avg_duration_seconds", "employee_count",
)
EXPECTED_FEATURE_SCHEMA = "ws4.1.sql.v1"


def experiment_id(config: dict[str, Any], dataset_id: str) -> str:
    return hashlib.sha256(json.dumps({"dataset_id": dataset_id, "config": config}, sort_keys=True).encode()).hexdigest()


def vector(row: dict[str, Any]) -> list[float] | None:
    values = []
    for name in FEATURE_ORDER:
        value = row.get("features", {}).get(name)
        if value is None:
            return None
        values.append(float(value))
    return values


def validate_input_schema(rows: list[dict[str, Any]], *, expected_dataset_id: str | None = None) -> dict[str, Any]:
    errors = []
    ids = set()
    for row in rows:
        if expected_dataset_id and row.get("dataset_id") != expected_dataset_id:
            errors.append("dataset_id_mismatch")
        if row.get("feature_schema_version") != EXPECTED_FEATURE_SCHEMA:
            errors.append("feature_schema_version_mismatch")
        if set(row.get("features", {})) != set(FEATURE_ORDER):
            errors.append("feature_set_mismatch")
        if row.get("window_size_minutes") != 15 or row.get("window_start") >= row.get("window_end", ""):
            errors.append("window_contract_mismatch")
        if row.get("observation_id") in ids:
            errors.append("duplicate_observation_id")
        ids.add(row.get("observation_id"))
    return {"rows": len(rows), "errors": sorted(set(errors)), "pass": not errors}


@dataclass
class _Node:
    depth: int
    mass: int = 0
    left: "_Node | None" = None
    right: "_Node | None" = None
    feature: int | None = None
    cut: float | None = None


class HalfSpaceTree:
    """Small deterministic research HST with score-before-update semantics."""

    def __init__(self, dimensions: int, *, depth: int, seed: int, max_reference: int = 256):
        self.dimensions, self.depth, self.max_reference = dimensions, depth, max_reference
        self.random = random.Random(seed)
        self.root = _Node(0)

    def _insert(self, node: _Node, values: list[float], depth: int) -> None:
        node.mass = min(self.max_reference, node.mass + 1)
        if depth >= self.depth:
            return
        if node.feature is None:
            node.feature = self.random.randrange(self.dimensions)
            node.cut = values[node.feature]
        branch = "left" if values[node.feature] <= node.cut else "right"
        child = getattr(node, branch)
        if child is None:
            child = _Node(depth + 1)
            setattr(node, branch, child)
        self._insert(child, values, depth + 1)

    def update(self, values: list[float]) -> None:
        self._insert(self.root, values, 0)

    def _score(self, node: _Node, values: list[float], depth: int) -> float:
        if node.mass <= 0:
            return 1.0
        if depth >= self.depth or node.feature is None:
            return 1.0 / (1.0 + node.mass)
        branch = node.left if values[node.feature] <= node.cut else node.right
        if branch is None or branch.mass == 0:
            return 1.0 / (1.0 + node.mass)
        return self._score(branch, values, depth + 1)

    def score(self, values: list[float]) -> float:
        return self._score(self.root, values, 0)


class HSTEnsemble:
    def __init__(self, *, dimensions: int, trees: int = 25, depth: int = 12, seed: int = 0):
        self.trees = [HalfSpaceTree(dimensions, depth=depth, seed=seed + i) for i in range(trees)]

    def score_then_update(self, values: list[float]) -> float:
        score = sum(tree.score(values) for tree in self.trees) / len(self.trees)
        for tree in self.trees:
            tree.update(values)
        return score

    def update(self, values: list[float]) -> None:
        for tree in self.trees:
            tree.update(values)


def run_prequential(rows: list[dict[str, Any]], *, config: dict[str, Any]) -> list[dict[str, Any]]:
    """Sort by event time, score first, then update; no future information."""
    config = dict(config)
    config["_history"] = {}
    ordered = sorted(rows, key=lambda row: (row["entity_type"], row["entity_id"], row["window_start"], row["observation_id"]))
    ensembles: dict[tuple[str, str], HSTEnsemble] = {}
    outputs = []
    for row in ordered:
        key = (row["entity_type"], row["entity_id"])
        values = vector(row)
        if values is None or row["data_quality"].get("is_imputed"):
            outputs.append(_output(row, None, None, config, "UNSCORED", 0))
            continue
        ensemble = ensembles.setdefault(key, HSTEnsemble(dimensions=len(values), trees=config["trees"], depth=config["depth"], seed=config["seed"]))
        history = int(config.setdefault("_history", {}).get(key, 0))
        if history < int(config.get("warmup_observations", 5)):
            ensemble.update(values)
            config["_history"][key] = history + 1
            outputs.append(_output(row, None, None, config, "WARMUP", history))
            continue
        score = ensemble.score_then_update(values)
        config["_history"][key] = history + 1
        outputs.append(_output(row, score, None, config, "SCORED", history))
    return outputs


def _output(row, score, threshold, config, status, history):
    return {"observation_id": row["observation_id"], "entity_type": row["entity_type"], "entity_id": row["entity_id"], "window_start": row["window_start"], "window_end": row["window_end"], "window_size_minutes": row["window_size_minutes"], "model_family": "HST", "model_version": HST_VERSION, "output_schema_version": OUTPUT_VERSION, "experiment_id": config["experiment_id"], "feature_schema_version": row["feature_schema_version"], "score": score, "prediction": "UNSCORED" if status == "UNSCORED" else "NO_THRESHOLD", "threshold": threshold, "status": status, "history_before_observation": history, "warmup_observations": config.get("warmup_observations", 5), "data_quality": copy.deepcopy(row["data_quality"]), "source_reference": row["source_reference"], "source_observation_id": row["observation_id"]}


def baseline_adapter(observations: list[dict[str, Any]], baseline: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Explicit alignment adapter; absent baseline is never fabricated."""
    result = []
    for row in observations:
        ref = baseline.get(row["observation_id"])
        result.append({"observation_id": row["observation_id"], "entity_type": row["entity_type"], "entity_id": row["entity_id"], "window_start": row["window_start"], "hst_score": row.get("score"), "statistical_baseline": ref, "baseline_alignment_status": "ALIGNED" if ref is not None else "BASELINE_MISSING"})
    return result


def load_baseline_jsonl(path: str | None) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    if not path:
        return {}, {"status": "BASELINE_UNAVAILABLE", "reason": "no statistical baseline artifact supplied"}
    rows = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    result = {}; errors = []
    for row in rows:
        key = row.get("observation_id")
        if not key or key in result:
            errors.append("missing_or_duplicate_observation_id")
        else:
            result[key] = row
    return result, {"status": "READY" if not errors else "INVALID", "rows": len(rows), "errors": sorted(set(errors))}


def evaluate_labeled(actual: list[str], predicted: list[str]) -> dict[str, Any]:
    eligible = [(a, p) for a, p in zip(actual, predicted) if a in {"NORMAL", "ANOMALY"}]
    if not eligible:
        return {"status": "UNAVAILABLE", "reason": "no verified NORMAL/ANOMALY labels"}
    tp = sum(a == p == "ANOMALY" for a, p in eligible); fp = sum(a == "NORMAL" and p == "ANOMALY" for a, p in eligible); fn = sum(a == "ANOMALY" and p == "NORMAL" for a, p in eligible); tn = sum(a == p == "NORMAL" for a, p in eligible)
    precision = tp / (tp + fp) if tp + fp else None; recall = tp / (tp + fn) if tp + fn else None
    return {"status": "AVAILABLE", "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": precision, "recall": recall, "f1": 2 * precision * recall / (precision + recall) if precision is not None and recall is not None and precision + recall else None}


def main() -> None:
    parser = argparse.ArgumentParser(); parser.add_argument("--dataset", required=True); parser.add_argument("--output-dir", required=True); parser.add_argument("--dataset-manifest", default=None); args = parser.parse_args()
    rows = [json.loads(line) for line in Path(args.dataset).read_text().splitlines() if line.strip()]
    manifest = json.loads(Path(args.dataset_manifest).read_text()) if args.dataset_manifest else {}
    schema = validate_input_schema(rows, expected_dataset_id=manifest.get("dataset_id"))
    if not schema["pass"]: raise SystemExit(json.dumps(schema, sort_keys=True))
    config = {"trees": 25, "depth": 12, "seed": 0, "feature_order": FEATURE_ORDER, "protocol": "score_before_update", "warmup_observations": 5}
    dataset_id = rows[0].get("dataset_id", "unknown") if rows else "empty"
    config["experiment_id"] = experiment_id(config, dataset_id)
    config["_history"] = {}
    outputs = run_prequential(rows, config=config)
    out = Path(args.output_dir); out.mkdir(parents=True, exist_ok=True)
    (out / "hst_scores.jsonl").write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in outputs))
    config.pop("_history", None)
    manifest = {"experiment_id": config["experiment_id"], "model_family": "HST", "model_version": HST_VERSION, "output_schema_version": OUTPUT_VERSION, "dataset_id": dataset_id, "feature_schema_version": EXPECTED_FEATURE_SCHEMA, "dataset_manifest": str(args.dataset_manifest) if args.dataset_manifest else None, "config": config, "rows": len(outputs), "warmup": {"observations": config["warmup_observations"], "learning_during_warmup": True, "scoring_during_warmup": False}, "scored": sum(row["status"] == "SCORED" for row in outputs), "warmup_rows": sum(row["status"] == "WARMUP" for row in outputs), "unscored": sum(row["status"] == "UNSCORED" for row in outputs), "real_world_evaluation": {"status": "UNAVAILABLE", "reason": "trusted historical labels are unavailable"}, "synthetic_scenarios": {"status": "behavior_only", "not_real_world_evaluation": True}}
    (out / "experiment_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(json.dumps(manifest, sort_keys=True))


if __name__ == "__main__": main()
