import json
from pathlib import Path

from scripts.ws4_3_hst_evaluation import score_report


def test_evaluation_does_not_fabricate_accuracy_without_labels():
    report = score_report([], [{"status": "SCORED", "score": 0.2}])
    assert report["accuracy_status"] == "UNAVAILABLE"
    assert report["accuracy_reason"]
