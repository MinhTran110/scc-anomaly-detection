from unittest.mock import Mock

from anomaly_detection_python.stream_engine import StreamEngine


def cdr():
    return {
        "call_id": "10", "start_time": "2026-12-02 09:00:00",
        "end_time": "2026-12-02 09:00:10", "duration": "10",
        "result_code": "ANSWERED", "carrier": "VIETTEL", "employee_id": "2",
    }


def test_process_once_acknowledges_only_after_persistence():
    engine = StreamEngine.__new__(StreamEngine)
    engine.stream_key = "calls"
    engine.redis_client = Mock()
    engine.use_redis = True
    engine.read_pending = Mock(return_value=[["calls", [("1-0", cdr())]]])
    engine.acknowledge = Mock(return_value=True)
    persist = Mock(return_value=True)

    assert engine.process_once("consumer", persist_callback=persist) == 1
    persist.assert_called_once()
    engine.acknowledge.assert_called_once_with("1-0")


def test_process_once_leaves_message_pending_when_persistence_fails():
    engine = StreamEngine.__new__(StreamEngine)
    engine.stream_key = "calls"
    engine.redis_client = Mock()
    engine.use_redis = True
    engine.read_pending = Mock(return_value=[["calls", [("1-0", cdr())]]])
    engine.acknowledge = Mock(return_value=True)

    assert engine.process_once("consumer", persist_callback=lambda _: False) == 0
    engine.acknowledge.assert_not_called()
