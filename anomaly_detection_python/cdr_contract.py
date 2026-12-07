"""Canonical completed-CDR contract shared by producer, Redis and DB writer."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping

try:
    from result_mapping import CONNECTED_RESULTS, TECHNICAL_FAILURE_RESULTS
except ImportError:
    from anomaly_detection_python.result_mapping import CONNECTED_RESULTS, TECHNICAL_FAILURE_RESULTS

REQUIRED_FIELDS = frozenset(
    {"call_id", "start_time", "end_time", "duration", "result_code", "carrier", "employee_id"}
)


class CDRValidationError(ValueError):
    """Raised when a completed CDR violates the canonical data contract."""


def _timestamp(value: Any, field: str) -> datetime:
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str) or not value.strip():
        raise CDRValidationError(f"{field} is required and must be a timestamp")
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise CDRValidationError(f"{field} is not a valid ISO timestamp") from exc


def validate_cdr(record: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and normalize one completed CDR without inventing values."""
    missing = sorted(REQUIRED_FIELDS - record.keys())
    if missing:
        raise CDRValidationError(f"missing required CDR fields: {', '.join(missing)}")

    try:
        call_id = int(record["call_id"])
        employee_id = int(record["employee_id"])
        duration = int(record["duration"])
    except (TypeError, ValueError) as exc:
        raise CDRValidationError("call_id, employee_id and duration must be integers") from exc
    if call_id < 0 or employee_id <= 0 or duration < 0:
        raise CDRValidationError("call_id must be non-negative, employee_id positive and duration non-negative")

    start = _timestamp(record["start_time"], "start_time")
    end = _timestamp(record["end_time"], "end_time")
    if start.tzinfo != end.tzinfo:
        raise CDRValidationError("start_time and end_time must use the same timezone semantics")
    elapsed = (end - start).total_seconds()
    if end < start:
        raise CDRValidationError("end_time must not be earlier than start_time")
    if elapsed != duration:
        raise CDRValidationError(f"duration={duration} does not match timestamp delta={elapsed}")

    result_code = str(record["result_code"]).strip()
    carrier = str(record["carrier"]).strip()
    if not result_code or not carrier:
        raise CDRValidationError("result_code and carrier are required")

    normalized = dict(record)
    normalized.update(
        call_id=call_id,
        employee_id=employee_id,
        duration=duration,
        start_time=start.isoformat(sep=" "),
        end_time=end.isoformat(sep=" "),
        result_code=result_code,
        carrier=carrier,
    )
    campaign_value = record.get("campaign_id")
    if campaign_value in (None, "", "None", "NULL", "null"):
        normalized["campaign_id"] = None
    else:
        try:
            campaign_id = int(campaign_value)
        except (TypeError, ValueError) as exc:
            raise CDRValidationError("campaign_id must be a positive integer or NULL") from exc
        if campaign_id <= 0:
            raise CDRValidationError("campaign_id must be a positive integer or NULL")
        normalized["campaign_id"] = campaign_id
    return normalized


def serialize_cdr(record: Mapping[str, Any]) -> dict[str, str]:
    """Validate before Redis transport and use a stable string representation."""
    normalized = validate_cdr(record)
    return {key: "" if value is None else str(value) for key, value in normalized.items()}


def deserialize_cdr(record: Mapping[str, Any]) -> dict[str, Any]:
    """Convert a Redis string payload back through the same validator."""
    return validate_cdr(record)


__all__ = [
    "CDRValidationError",
    "CONNECTED_RESULTS",
    "TECHNICAL_FAILURE_RESULTS",
    "deserialize_cdr",
    "serialize_cdr",
    "validate_cdr",
]
