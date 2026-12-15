"""Offline HST behavior and baseline-alignment report.

The report deliberately separates real SQL-derived observations from
synthetic behavior scenarios. It does not claim model accuracy without
verified labels.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from scripts.ws4_2_dataset_foundation import scenario
from scripts.ws4_3_hst_offline import baseline_adapter, load_baseline_jsonl, run_prequential, validate_input_schema


def load(path: str) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def score_report(rows: list[dict], outputs: list[dict]) -> dict:
    scores = [float(row["score"]) for row in outputs if row.get("score") is not None]
    return {
        "rows": len(outputs),
        "scored": sum(row.get("status") == "SCORED" for row in outputs),
        "unscored": sum(row.get("status") == "UNSCORED" for row in outputs),
        "score_min": min(scores) if scores else None,
        "score_max": max(scores) if scores else None,
        "score_mean": sum(scores) / len(scores) if scores else None,
        "accuracy_status": "UNAVAILABLE",
        "accuracy_reason": "trusted historical labels are unavailable",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--baseline", default=None)
    args = parser.parse_args()
    rows = load(args.dataset)
    schema = validate_input_schema(rows)
    if not schema["pass"]:
        raise SystemExit(json.dumps(schema, sort_keys=True))
    config = {"trees": 25, "depth": 12, "seed": 0, "feature_order": ("total_calls", "answered_calls", "connected_calls", "technical_failures", "business_failures", "unknown_results", "technical_failure_rate", "connection_rate", "avg_duration_seconds", "employee_count"), "experiment_id": "ws4.3-evaluation", "warmup_observations": 5}
    base = run_prequential(rows, config=config)
    base_report = score_report(rows, base)
    scenarios = {}
    candidates = [
        ("traffic_increase", 2.0),
        ("traffic_decrease", 0.5),
        ("failure_rate_increase", 2.0),
        ("duration_increase", 2.0),
        ("duration_decrease", 0.5),
    ]
    reference = rows[0]["window_start"] if rows else ""
    end = rows[min(len(rows) - 1, 20)]["window_end"] if rows else ""
    for scenario_type, factor in candidates:
        changed, manifest = scenario(rows, scenario_id=f"ws4.3-{scenario_type}", scenario_type=scenario_type, entity_type="SYSTEM", entity_id="SYSTEM", start=reference, end=end, factor=factor, seed=0)
        outputs = run_prequential(changed, config=config)
        scenarios[scenario_type] = {"manifest": manifest, "report": score_report(changed, outputs), "synthetic_not_real_world_evaluation": True}
    out = Path(args.output_dir); out.mkdir(parents=True, exist_ok=True)
    baseline, baseline_status = load_baseline_jsonl(args.baseline)
    aligned = baseline_adapter(base, baseline)
    report = {"protocol_version": "ws4.3.eval.v1", "dataset": str(args.dataset), "real_dataset": base_report, "synthetic_behavior_scenarios": scenarios, "ground_truth": {"status": "UNAVAILABLE", "reason": "trusted historical labels are unavailable"}, "baseline_alignment": {**baseline_status, "aligned": sum(row["baseline_alignment_status"] == "ALIGNED" for row in aligned), "missing": sum(row["baseline_alignment_status"] == "BASELINE_MISSING" for row in aligned), "implementation": "JSONL observation-id adapter"}}
    (out / "evaluation_report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    (out / "baseline_alignment.json").write_text(json.dumps(aligned, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"real_dataset": base_report, "scenario_count": len(scenarios), "accuracy_status": "UNAVAILABLE"}, sort_keys=True))


if __name__ == "__main__":
    main()
