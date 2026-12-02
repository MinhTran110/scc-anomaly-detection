from unittest.mock import Mock

from anomaly_detection_python.stream_engine import StreamEngine


def test_pending_replay_does_not_ack():
    client = Mock()
    client.xreadgroup.return_value = [["calls", [("1-0", {"call_id": "1"})]]]
    engine = StreamEngine.__new__(StreamEngine)
    engine.stream_key = "calls"
    engine.redis_client = client
    engine.use_redis = True
    assert engine.read_pending("consumer")
    client.xreadgroup.assert_called_once_with(
        "scc_aggregator_group", "consumer", {"calls": "0"}, count=10, block=0
    )
    client.xack.assert_not_called()


def test_reclaim_returns_claimed_messages():
    client = Mock()
    client.xautoclaim.return_value = ["2-0", [("3-0", {"call_id": "3"})], []]
    engine = StreamEngine.__new__(StreamEngine)
    engine.stream_key = "calls"
    engine.redis_client = client
    engine.use_redis = True
    assert engine.reclaim_pending("consumer", min_idle_ms=1000) == [("3-0", {"call_id": "3"})]
