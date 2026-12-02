import pytest

from anomaly_detection_python.cdr_contract import (
    CDRValidationError,
    deserialize_cdr,
    serialize_cdr,
    validate_cdr,
)


def cdr(**overrides):
    record = {
        "call_id": 1,
        "start_time": "2026-12-02 09:00:00",
        "end_time": "2026-12-02 09:01:30",
        "duration": 90,
        "result_code": "ANSWERED",
        "carrier": "VIETTEL",
        "employee_id": 2,
    }
    record.update(overrides)
    return record


def test_valid_cdr_and_transport_round_trip():
    original = validate_cdr(cdr())
    assert deserialize_cdr(serialize_cdr(original)) == {
        **original,
    }


@pytest.mark.parametrize("field", ["call_id", "start_time", "end_time", "duration", "result_code", "carrier", "employee_id"])
def test_required_fields_are_not_silently_defaulted(field):
    record = cdr()
    del record[field]
    with pytest.raises(CDRValidationError):
        validate_cdr(record)


def test_invalid_time_order_is_rejected():
    with pytest.raises(CDRValidationError, match="earlier"):
        validate_cdr(cdr(end_time="2026-12-02 08:59:00", duration=0))


def test_duration_mismatch_is_rejected():
    with pytest.raises(CDRValidationError, match="does not match"):
        validate_cdr(cdr(duration=89))


def test_mixed_timezone_semantics_are_rejected():
    with pytest.raises(CDRValidationError, match="timezone"):
        validate_cdr(cdr(start_time="2026-12-02T09:00:00+07:00"))


def test_result_mapping_is_explicit():
    assert validate_cdr(cdr(result_code="503_CONGESTION"))["result_code"] == "503_CONGESTION"
