from unittest.mock import Mock, patch

from anomaly_detection_python.stream_engine import StreamEngine


def record():
    return {
        "call_id": 9,
        "start_time": "2026-12-02 09:00:00",
        "end_time": "2026-12-02 09:00:10",
        "duration": 10,
        "result_code": "ANSWERED",
        "carrier": "VIETTEL",
        "employee_id": 2,
    }


def engine_with_client(client):
    engine = StreamEngine.__new__(StreamEngine)
    engine.stream_key = "calls"
    engine.redis_host = "redis"
    engine.redis_port = 6379
    engine.max_retries = 3
    engine.redis_client = client
    engine.use_redis = True
    return engine


def test_publish_retries_then_succeeds():
    client = Mock()
    client.xadd.side_effect = [RuntimeError("down"), True]
    engine = engine_with_client(client)
    with patch("anomaly_detection_python.stream_engine.time.sleep"):
        assert engine.publish_call(record()) is True
    assert client.xadd.call_count == 2


def test_publish_failure_is_not_reported_as_success():
    client = Mock()
    client.xadd.side_effect = RuntimeError("down")
    engine = engine_with_client(client)
    with patch("anomaly_detection_python.stream_engine.time.sleep"):
        assert engine.publish_call(record()) is False
    assert not hasattr(engine, "_local_buffer") or len(getattr(engine, "_local_buffer", [])) == 0


def test_ack_is_explicit_and_separate_from_read():
    client = Mock()
    client.xreadgroup.return_value = [["calls", [("1-0", {"call_id": "9"})]]]
    client.xack.return_value = 1
    engine = engine_with_client(client)
    messages = engine.read_group("consumer-1")
    assert messages
    assert engine.acknowledge("1-0") is True
    client.xack.assert_called_once_with("calls", "scc_aggregator_group", "1-0")
