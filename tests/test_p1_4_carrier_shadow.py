from anomaly_detection_python.entity_detection import (
    apply_carrier_baseline,
    carrier_shadow_observation,
    persistent_candidates,
    wilson_lower_bound,
)
from anomaly_detection_python.carrier_shadow_run import run_shadow


def row(carrier, result_code):
    return {"carrier": carrier, "result_code": result_code, "duration": 1, "employee_id": 1}


def test_carrier_shadow_detects_local_degradation_without_system_alert():
    records = [row("VIETTEL", "503_CONGESTION") for _ in range(40)]
    records += [row("VIETTEL", "ANSWERED") for _ in range(60)]
    records += [row("VNPT", "ANSWERED") for _ in range(500)]
    observation = carrier_shadow_observation(
        records, "VIETTEL", baseline_technical_rate=0.05, baseline_margin=0.10
    )
    assert observation["calls_total"] == 100
    assert observation["technical_failure_rate"] == 0.4
    assert observation["candidate_status"] == "CANDIDATE_LOCALIZED_DEGRADATION"


def test_low_volume_carrier_is_not_alert_candidate():
    observation = carrier_shadow_observation(
        [row("VNPT", "503_CONGESTION"), row("VNPT", "ANSWERED")], "VNPT"
    )
    assert observation["candidate_status"] == "INSUFFICIENT_SAMPLE"


def test_large_volume_low_rate_is_eligible_but_not_anomaly_without_baseline():
    records = [row("VIETTEL", "503_CONGESTION") for _ in range(10)]
    records += [row("VIETTEL", "ANSWERED") for _ in range(990)]
    observation = carrier_shadow_observation(records, "VIETTEL")
    assert observation["calls_total"] == 1000
    assert observation["technical_failure_rate"] == 0.01
    assert observation["candidate_status"] == "ELIGIBLE_NO_BASELINE"


def test_unknown_carrier_is_data_quality_not_outage():
    records = [row(None, "503_CONGESTION") for _ in range(10)]
    records += [row(None, "ANSWERED") for _ in range(20)]
    observation = carrier_shadow_observation(records, "UNKNOWN")
    assert observation["candidate_status"] == "DATA_QUALITY"


def test_wilson_bound_reduces_small_sample_confidence():
    assert wilson_lower_bound(1, 2) < 0.5
    assert wilson_lower_bound(40, 100) > 0.25
    assert wilson_lower_bound(0, 0) is None


def test_baseline_requires_lower_bound_to_exceed_margin():
    records = [row("VIETTEL", "503_CONGESTION") for _ in range(40)]
    records += [row("VIETTEL", "ANSWERED") for _ in range(60)]
    observation = carrier_shadow_observation(records, "VIETTEL")
    normal = apply_carrier_baseline(observation, baseline_rate=0.35, margin=0.05)
    candidate = apply_carrier_baseline(observation, baseline_rate=0.05, margin=0.05)
    assert normal["candidate_status"] == "OBSERVED_NORMAL"
    assert candidate["candidate_status"] == "CANDIDATE_LOCALIZED_DEGRADATION"


def test_persistence_requires_consecutive_candidate_buckets():
    values = [
        {"entity_id": "VIETTEL", "candidate_status": "CANDIDATE_LOCALIZED_DEGRADATION"},
        {"entity_id": "VIETTEL", "candidate_status": "CANDIDATE_LOCALIZED_DEGRADATION"},
        {"entity_id": "VIETTEL", "candidate_status": "OBSERVED_NORMAL"},
    ]
    result = persistent_candidates(values, required=2)
    assert result[0]["candidate_status"] == "CANDIDATE_LOCALIZED_DEGRADATION"
    assert result[1]["candidate_status"] == "PERSISTENT_CANDIDATE"
    assert result[2]["persistence_streak"] == 0


def test_shadow_run_builds_baseline_and_does_not_emit_alert_side_effects():
    records = []
    for minute in (0, 15, 30):
        for _ in range(30):
            records.append({
                "start_time": f"2026-12-07 09:{minute:02d}:00",
                "carrier": "VIETTEL",
                "result_code": "ANSWERED",
                "duration": 10,
                "employee_id": 1,
            })
    result = run_shadow(records)
    assert len(result) == 3
    assert all("candidate_status" in item for item in result)
    assert not any(item["candidate_status"] == "PERSISTENT_CANDIDATE" for item in result)
