"""Exactly two controlled integration tests for the P1.5 consistency boundary."""

from datetime import timedelta

from streaming.controlled_integration import ControlledProcessor, ControlledRedis, DurableShadowState, valid_cdr
from streaming.event_time_aggregator import EventTimeAggregator


def test_integration_happy_path_duplicate_conflict_and_single_ack():
    """A source CDR is committed once; replay is idempotent; conflict is visible."""
    redis = ControlledRedis()
    original = valid_cdr(1, "2026-12-09T09:00:00+00:00")
    first_id = redis.xadd(original)
    duplicate_id = redis.xadd(original)
    conflict_id = redis.xadd(valid_cdr(1, "2026-12-09T09:00:00+00:00", "503_CONGESTION"))
    processor = ControlledProcessor(redis)
    assert processor.process_one() == "ACKED"
    assert processor.process_one() == "DUPLICATE"
    assert processor.process_one() == "CONFLICT"
    assert redis.acked == {first_id, duplicate_id}
    assert conflict_id not in redis.acked
    assert processor.state.counts == {"15|2026-12-09T09:00|SYSTEM": 1}
    assert len(processor.output) == 1


def test_integration_crash_restart_replay_and_late_classification():
    """State survives a fault boundary and late classification is deterministic."""
    redis = ControlledRedis()
    source_id = redis.xadd(valid_cdr(2, "2026-12-09T10:00:00+00:00"))
    state = DurableShadowState()
    crashed = ControlledProcessor(redis, state)
    crashed.fail_after_state = True
    assert crashed.process_one() == "CRASHED_AFTER_STATE"
    assert source_id not in redis.acked
    restarted = ControlledProcessor(redis, state)
    assert restarted.process_one() == "DUPLICATE"
    assert source_id in redis.acked
    assert state.counts["15|2026-12-09T10:00|SYSTEM"] == 1
    late = EventTimeAggregator(allowed_lateness=timedelta(minutes=5))
    late.add(valid_cdr(3, "2026-12-09T10:00:00+00:00"))
    late.add(valid_cdr(4, "2026-12-09T10:10:00+00:00"))
    assert late.add(valid_cdr(5, "2026-12-09T09:00:00+00:00")) == "TOO_LATE"
    assert len(late.too_late) == 1
