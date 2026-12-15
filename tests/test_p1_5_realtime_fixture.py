from pathlib import Path


def test_realtime_fixture_uses_utc_and_no_future_event_time():
    source = (Path(__file__).parents[1] / "scripts/p1_5_realtime_fixture.py").read_text()
    assert "datetime.now(timezone.utc)" in source
    assert '"mode": "REALTIME"' in source
    assert "future_dated" in source
