from datetime import datetime, timezone

from scripts.ws4_1_sql_feature_snapshot import build_snapshot, observation_id, validate_snapshot


def record(call_id, minute, carrier="VIETTEL", result="ANSWERED"):
    start = datetime(2026, 12, 15, 10, minute, tzinfo=timezone.utc)
    return {"call_id": call_id, "start_time": start, "duration": 10, "result_code": result, "carrier": carrier, "employee_id": 2}


def test_snapshot_has_system_carrier_and_deterministic_ids():
    rows = build_snapshot([record(1, 0), record(2, 1, "VNPT", "503_CONGESTION")], source_version="test")
    assert {row["entity_type"] for row in rows} == {"SYSTEM", "CARRIER"}
    assert observation_id("test", "SYSTEM", "SYSTEM", rows[0]["window_start"]) == observation_id("test", "SYSTEM", "SYSTEM", rows[0]["window_start"])
    assert validate_snapshot(rows)["pass"]


def test_rates_are_derived_from_observed_denominator():
    rows = build_snapshot([record(1, 0, "VIETTEL", "503_CONGESTION")], source_version="test")
    system = next(row for row in rows if row["entity_type"] == "SYSTEM")
    assert system["features"]["connection_rate"] == 0
    assert system["features"]["technical_failure_rate"] == 1
