import json

from scripts.dde1_multidimensional_audit import main


def test_dde1_audit_reconciles_multidimensional_profiles(tmp_path, monkeypatch):
    output = tmp_path / "audit.json"
    monkeypatch.setattr("sys.argv", ["audit", "--output", str(output), "--seed", "9"])
    main()
    report = json.loads(output.read_text())
    assert report["status"] == "PASS"
    assert len(report["profiles"]) == 2
    for profile in report["profiles"]:
        assert profile["records"] > 0
        assert len(profile["carriers"]) >= 2
        assert len(profile["campaigns"]) >= 2
        assert profile["duration"]["distinct"] > 3
        assert profile["reconciliation"]["status"] == "PASS"
