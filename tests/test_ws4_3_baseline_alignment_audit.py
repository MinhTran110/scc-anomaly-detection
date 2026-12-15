import json
from pathlib import Path

from scripts.ws4_3_baseline_alignment_audit import audit


def test_missing_baseline_is_not_zero_and_is_audited(tmp_path):
    dataset = tmp_path / "dataset.jsonl"
    dataset.write_text(json.dumps({"observation_id":"o1","entity_type":"SYSTEM","entity_id":"SYSTEM","window_start":"2026-01-01T00:00:00+00:00"}) + "\n")
    report = audit(str(dataset), [], str(tmp_path / "out"))
    assert report["status"] == "BASELINE_UNAVAILABLE"
    assert report["unmatched_count"] == 1
    row = json.loads((tmp_path / "out/unmatched_observations.jsonl").read_text())
    assert row["status"] == "BASELINE_MISSING"
    assert row["baseline_score"] is None


def test_candidate_requires_real_observation_identity(tmp_path):
    dataset = tmp_path / "dataset.jsonl"
    dataset.write_text(json.dumps({"observation_id":"o1","entity_type":"SYSTEM","entity_id":"SYSTEM","window_start":"2026-01-01T00:00:00+00:00"}) + "\n")
    candidate = tmp_path / "candidate.jsonl"
    candidate.write_text(json.dumps({"score":0}) + "\n")
    report = audit(str(dataset), [str(candidate)], str(tmp_path / "out"))
    assert report["usable_candidate_count"] == 0
    assert report["candidate_reports"][0]["status"] == "REJECTED"
