from pathlib import Path


def test_late_fixture_is_isolated_and_has_three_event_classes():
    source = (Path(__file__).parents[1] / "scripts/p1_5_live_late_event_fixture.py").read_text()
    assert "p1_5_live_late_fixture_stream" in source
    assert "970001" in source and "970003" in source and "970004" in source
    assert "on_time_late_too_late" in source
