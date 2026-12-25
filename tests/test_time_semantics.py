from datetime import timedelta

from streaming.time_semantics import time_telemetry, time_quality


def test_future_event_is_classified_without_rewriting_event_time():
    event = "2027-02-04T13:14:31+00:00"
    received = "2026-12-16T09:45:10+00:00"
    assert time_quality(event, received) == "FUTURE_DATED_EVENT"
    result = time_telemetry({"start_time": event, "received_at": received}, processed_at=received, output_written_at=received)
    assert result["event_time"] == event
    assert result["latency_interpretation"] == "NOT_VALID_FOR_INGESTION_SLO"
    assert result["event_time_delay_seconds"] < 0


def test_processing_and_persistence_durations_are_separate():
    result = time_telemetry(
        {"start_time": "2027-01-01T10:00:00+00:00", "received_at": "2027-01-01T10:00:02+00:00"},
        processed_at="2027-01-01T10:00:05+00:00",
        output_written_at="2027-01-01T10:00:09+00:00",
    )
    assert result["event_time_delay_seconds"] == 2
    assert result["processing_duration_seconds"] == 3
    assert result["persistence_duration_seconds"] == 4
    assert result["end_to_end_duration_seconds"] == 9
