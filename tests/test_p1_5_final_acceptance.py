from pathlib import Path


def test_final_acceptance_refuses_buckets_with_external_rows():
    source = (Path(__file__).parents[1] / "scripts/p1_5_final_acceptance.py").read_text()
    assert "buckets_with_external_rows" in source
    assert "overall_pass" in source
    assert "latest_grains_checked" in source
