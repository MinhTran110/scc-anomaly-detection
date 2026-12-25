import pytest

from anomaly_detection_python.db_writer import DBWriter


class FakeCursor:
    def __init__(self, *, relation_exists=None, execute_error=None):
        self.relation_exists = relation_exists
        self.execute_error = execute_error
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params=None):
        self.calls.append((query, params))
        if self.execute_error:
            raise self.execute_error

    def fetchone(self):
        return (self.relation_exists,)


class FakeConnection:
    def __init__(self, cursor):
        self.cursor_obj = cursor
        self.closed = 0

    def cursor(self):
        return self.cursor_obj


def writer_for(cursor):
    writer = DBWriter.__new__(DBWriter)
    writer.targets = [{
        "id": "test-db",
        "conn": FakeConnection(cursor),
        "campaign_aggregation_available": None,
        "campaign_deferred_warning_emitted": False,
    }]
    return writer


def test_missing_campaign_relation_is_cached_and_skipped(caplog):
    cursor = FakeCursor(relation_exists=False)
    writer = writer_for(cursor)

    assert writer.sync_campaign_aggregation(["2027-01-01 00:00:00"]) is True
    assert writer.sync_campaign_aggregation(["2027-01-01 00:15:00"]) is True
    assert len(cursor.calls) == 1
    assert sum("Campaign integration DEFERRED" in record.message for record in caplog.records) == 1


def test_existing_campaign_relation_preserves_aggregation_path():
    cursor = FakeCursor(relation_exists=True)
    writer = writer_for(cursor)

    assert writer.sync_campaign_aggregation(["2027-01-01 00:00:00"]) is True
    assert len(cursor.calls) == 3
    assert "DELETE FROM public.call_timeseries_campaign" in cursor.calls[1][0]
    assert "INSERT INTO public.call_timeseries_campaign" in cursor.calls[2][0]


def test_catalog_error_is_not_suppressed():
    expected = RuntimeError("catalog unavailable")
    writer = writer_for(FakeCursor(relation_exists=None, execute_error=expected))

    with pytest.raises(RuntimeError, match="catalog unavailable"):
        writer.sync_campaign_aggregation(["2027-01-01 00:00:00"])


def test_global_carrier_error_aggregation_is_not_called_or_changed_when_campaign_deferred():
    cursor = FakeCursor(relation_exists=False)
    writer = writer_for(cursor)
    writer._aggregate_affected_buckets = lambda *_: pytest.fail("not part of campaign capability check")

    assert writer.sync_campaign_aggregation(["2027-01-01 00:00:00"]) is True
    assert writer.targets[0]["campaign_aggregation_available"] is False
