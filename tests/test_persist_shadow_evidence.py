from pathlib import Path


def test_persistence_script_is_bounded_and_idempotent():
    source = (Path(__file__).parents[1] / "scripts/persist_shadow_evidence.py").read_text()
    assert "ON CONFLICT (event_id) DO UPDATE" in source
    assert "ON CONFLICT (bucket_time,window_minutes" in source
    assert "call_timeseries_campaign" not in source
    assert "campaign_tables_touched" in source
