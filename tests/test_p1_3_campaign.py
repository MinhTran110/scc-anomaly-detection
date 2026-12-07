from pathlib import Path

import pytest

from anomaly_detection_python.cdr_contract import CDRValidationError, validate_cdr


def cdr(**overrides):
    value = {
        "call_id": 1,
        "start_time": "2026-12-07 09:00:00",
        "end_time": "2026-12-07 09:00:10",
        "duration": 10,
        "result_code": "ANSWERED",
        "carrier": "VIETTEL",
        "employee_id": 2,
    }
    value.update(overrides)
    return value


def test_campaign_id_is_optional_for_legacy_cdr_and_normalized_when_present():
    assert validate_cdr(cdr())["campaign_id"] is None
    assert validate_cdr(cdr(campaign_id="1"))["campaign_id"] == 1


@pytest.mark.parametrize("campaign_id", [0, -1, "not-an-id"])
def test_invalid_campaign_id_shape_is_rejected(campaign_id):
    with pytest.raises(CDRValidationError):
        validate_cdr(cdr(campaign_id=campaign_id))


def test_campaign_aggregate_is_separate_from_p1_summary():
    db_writer = Path("anomaly_detection_python/db_writer.py").read_text()
    schema = Path("migrations/006_add_campaign_aggregation.sql").read_text()
    assert "def sync_campaign_aggregation" in db_writer
    assert "def reconcile_campaign_aggregation" in db_writer
    assert "PRIMARY KEY (bucket_time, campaign_id)" in schema
    assert "call_timeseries_campaign" in schema
    assert "campaign_id         INTEGER NOT NULL DEFAULT 0" in schema
