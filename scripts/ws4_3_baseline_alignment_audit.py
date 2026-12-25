"""Audit real statistical baseline alignment without fabricating output."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


REQUIRED = {"observation_id", "entity_type", "entity_id", "window_start"}


def inspect_candidate(path: Path) -> dict:
    result = {"path": str(path), "status": "REJECTED", "reason": None, "rows": 0, "fields": []}
    try:
        if path.suffix == ".jsonl":
            rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        elif path.suffix == ".json":
            value = json.loads(path.read_text())
            rows = value if isinstance(value, list) else [value]
        else:
            result["reason"] = "unsupported format"
            return result
    except Exception as exc:
        result["reason"] = f"parse error: {exc}"
        return result
    result["rows"] = len(rows)
    fields = set().union(*(row.keys() for row in rows if isinstance(row, dict))) if rows else set()
    result["fields"] = sorted(fields)
    missing = sorted(REQUIRED - fields)
    if missing:
        result["reason"] = f"missing required alignment fields: {missing}"
        return result
    result["status"] = "CANDIDATE"
    return result


def audit(dataset_path: str, candidates: list[str], output_dir: str) -> dict:
    dataset = [json.loads(line) for line in Path(dataset_path).read_text().splitlines() if line.strip()]
    candidate_reports = [inspect_candidate(Path(path)) for path in candidates]
    usable = [report for report in candidate_reports if report["status"] == "CANDIDATE"]
    baseline = {}
    if usable:
        # Only parse candidates that satisfy the identity contract; no score
        # inference or aggregation is performed here.
        for report in usable:
            for line in Path(report["path"]).read_text().splitlines():
                if line.strip():
                    row = json.loads(line)
                    baseline[row["observation_id"]] = row
    unmatched = []
    aligned = []
    for row in dataset:
        base = baseline.get(row["observation_id"])
        if base is None:
            unmatched.append({"observation_id": row["observation_id"], "entity_type": row["entity_type"], "entity_id": row["entity_id"], "window_start": row["window_start"], "status": "BASELINE_MISSING", "baseline_score": None})
            continue
        same = (base.get("entity_type") == row.get("entity_type") and base.get("entity_id") == row.get("entity_id") and base.get("window_start") == row.get("window_start") and base.get("window_size_minutes") == row.get("window_size_minutes") and base.get("dataset_id") == row.get("dataset_id") and base.get("feature_schema_version") == row.get("feature_schema_version"))
        (aligned if same else unmatched).append({"observation_id": row["observation_id"], "entity_type": row["entity_type"], "entity_id": row["entity_id"], "window_start": row["window_start"], "status": "ALIGNED" if same else "BASELINE_IDENTITY_OR_PROVENANCE_MISMATCH", "baseline_score": base.get("baseline_score") if same else None})
    report = {"status": "ALIGNED" if aligned and not unmatched else "BASELINE_UNAVAILABLE", "dataset_path": str(dataset_path), "dataset_rows": len(dataset), "candidate_reports": candidate_reports, "usable_candidate_count": len(usable), "aligned_count": len(aligned), "unmatched_count": len(unmatched), "missing_baseline_is_not_zero": True, "unmatched_artifact": "unmatched_observations.jsonl", "alignment_requirements": sorted(REQUIRED | {"entity_id", "15-minute window_start", "dataset provenance"})}
    out = Path(output_dir); out.mkdir(parents=True, exist_ok=True)
    (out / "baseline_alignment_audit.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    (out / "unmatched_observations.jsonl").write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in unmatched))
    (out / "aligned_observations.jsonl").write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in aligned))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(); parser.add_argument("--dataset", required=True); parser.add_argument("--output-dir", required=True); parser.add_argument("--candidate", action="append", default=[]); args = parser.parse_args()
    report = audit(args.dataset, args.candidate, args.output_dir)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__": main()
