from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_fault_hooks_are_explicit_and_disabled_by_default():
    source = (ROOT / "streaming/analytics_sink.py").read_text()
    assert 'os.getenv("BYTEWAX_FAULT_INJECT", "")' in source
    assert "before_output" in source
    assert "after_fsync_before_ack" in source


def test_audit_ledger_summarizes_window_output():
    from streaming.audit_ledger import summarize_jsonl
    path = Path("/tmp/p1_5_audit_test.jsonl")
    path.write_text('{"window_minutes": 1, "scope": "SYSTEM", "revision": 0, "finalized": false}\n')
    result = summarize_jsonl(path)
    assert result["rows"] == 1
    assert result["windows"][1] == 1
    path.unlink()
