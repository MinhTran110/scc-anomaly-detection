"""Offline ground-truth evaluation helpers for AD-3."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, Mapping


def evaluate_predictions(
    rows: Iterable[Mapping[str, Any]],
    *,
    positive_status: str = "CANDIDATE_DYNAMIC_FAILURE",
) -> dict[str, Any]:
    """Evaluate bucket predictions against explicit NORMAL/ANOMALY labels.

    UNKNOWN and REVIEW_REQUIRED rows are excluded from confusion metrics. The
    first predicted anomaly is matched to the earliest labelled anomaly to
    report detection delay; this is an offline evaluation metric only.
    """
    all_rows = list(rows)
    label_counts = {}
    for row in all_rows:
        label = row.get("ground_truth", "UNKNOWN")
        label_counts[label] = label_counts.get(label, 0) + 1
    usable = [row for row in all_rows if row.get("ground_truth") in {"NORMAL", "ANOMALY"}]
    actual = [row["ground_truth"] for row in usable]
    predicted = ["ANOMALY" if row.get("candidate_status") == positive_status else "NORMAL" for row in usable]
    tp = sum(a == "ANOMALY" and p == "ANOMALY" for a, p in zip(actual, predicted))
    fp = sum(a == "NORMAL" and p == "ANOMALY" for a, p in zip(actual, predicted))
    fn = sum(a == "ANOMALY" and p == "NORMAL" for a, p in zip(actual, predicted))
    tn = sum(a == "NORMAL" and p == "NORMAL" for a, p in zip(actual, predicted))
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * precision * recall / (precision + recall) if precision is not None and recall is not None and precision + recall else None
    false_positive_rate = fp / (fp + tn) if fp + tn else None
    anomalies = sorted(row["bucket_time"] for row in usable if row["ground_truth"] == "ANOMALY")
    detections = sorted(row["bucket_time"] for row in usable if row.get("candidate_status") == positive_status)
    delay_minutes = None
    if anomalies and detections:
        start = datetime.fromisoformat(anomalies[0].replace("Z", "+00:00"))
        detected = datetime.fromisoformat(detections[0].replace("Z", "+00:00"))
        delay_minutes = (detected - start).total_seconds() / 60.0
    return {
        "coverage": len(usable),
        "excluded": len(all_rows) - len(usable),
        "label_counts": label_counts,
        "excluded_by_label": {
            label: count for label, count in label_counts.items()
            if label not in {"NORMAL", "ANOMALY"}
        },
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": precision, "recall": recall, "f1": f1,
        "false_positive_rate": false_positive_rate,
        "detection_delay_minutes": delay_minutes,
        "status": "AVAILABLE" if usable else "UNAVAILABLE",
    }


def recovery_metrics(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Evaluate RECOVERY labels separately from NORMAL/ANOMALY detection."""
    source = [row for row in rows if row.get("ground_truth") == "RECOVERY"]
    recovered = [
        row for row in source
        if row.get("recovery_status") in {"RECOVERED", "RESOLVED", "NORMAL_AFTER_ANOMALY"}
    ]
    unresolved = [row for row in source if row not in recovered]
    delays = [float(row["recovery_delay_minutes"]) for row in recovered if row.get("recovery_delay_minutes") is not None]
    return {
        "recovery_buckets": len(source),
        "recovered_buckets": len(recovered),
        "unresolved_buckets": len(unresolved),
        "recovery_rate": len(recovered) / len(source) if source else None,
        "recovery_delay_minutes": {
            "count": len(delays),
            "mean": sum(delays) / len(delays) if delays else None,
            "max": max(delays) if delays else None,
        },
        "status": "AVAILABLE" if source else "UNAVAILABLE",
    }


def label_buckets_by_intervals(rows: Iterable[Mapping[str, Any]], intervals: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Attach deterministic interval labels using event-time bucket overlap."""
    labels = list(intervals)
    output = []
    for row in rows:
        bucket = datetime.fromisoformat(str(row["bucket_time"]).replace("Z", "+00:00"))
        matches = []
        for interval in labels:
            start = datetime.fromisoformat(str(interval["start_time"]).replace("Z", "+00:00"))
            end = datetime.fromisoformat(str(interval["end_time"]).replace("Z", "+00:00"))
            if start <= bucket < end:
                matches.append(interval)
        item = dict(row)
        if matches:
            item["ground_truth"] = matches[0]["label"]
            item["scenario_id"] = matches[0]["scenario_id"]
            item["label_source"] = matches[0].get("label_source", "SYNTHETIC_RULE")
        else:
            item["ground_truth"] = "NORMAL"
            item["scenario_id"] = None
            item["label_source"] = "SYNTHETIC_RULE"
        output.append(item)
    return output


def compare_detectors(rows: Iterable[Mapping[str, Any]], *, static_key: str = "static_candidate", dynamic_key: str = "dynamic_candidate") -> dict[str, Any]:
    """Evaluate static and candidate outputs against the same labelled rows."""
    source = list(rows)
    def view(key):
        return [{**row, "candidate_status": "CANDIDATE_DYNAMIC_FAILURE" if row.get(key) else "OBSERVED_NORMAL"} for row in source]
    return {"static": evaluate_predictions(view(static_key)), "dynamic": evaluate_predictions(view(dynamic_key)), "rows": len(source)}


def detection_delays(rows: Iterable[Mapping[str, Any]], prediction_key: str = "dynamic_candidate") -> dict[str, Any]:
    """Return first-detection, persistence and recovery delays by scenario."""
    source = sorted(list(rows), key=lambda row: row["bucket_time"])
    anomalies: dict[str, list[Mapping[str, Any]]] = {}
    for row in source:
        if row.get("ground_truth") == "ANOMALY":
            anomalies.setdefault(row.get("scenario_id") or "UNSCOPED", []).append(row)
    result = {}
    for scenario, expected in anomalies.items():
        start = datetime.fromisoformat(expected[0]["bucket_time"].replace("Z", "+00:00"))
        detected = [row for row in source if row.get(prediction_key) and row["bucket_time"] >= expected[0]["bucket_time"]]
        first = detected[0] if detected else None
        delay = None
        if first:
            delay = (datetime.fromisoformat(first["bucket_time"].replace("Z", "+00:00")) - start).total_seconds() / 60
        persistent = [row for row in detected if row.get("persistent_candidate") is True]
        persistent_delay = None
        if persistent:
            persistent_time = datetime.fromisoformat(persistent[0]["bucket_time"].replace("Z", "+00:00"))
            persistent_delay = (persistent_time - start).total_seconds() / 60.0
        result[scenario] = {
            "first_detection_delay_minutes": delay,
            "persistence_delay_minutes": persistent_delay,
            "persistence_confirmation_latency_minutes": (
                persistent_delay - delay if persistent_delay is not None and delay is not None else None
            ),
            "detected": first is not None,
            "anomaly_buckets": len(expected),
        }
    return result


def delay_summary(values: Iterable[float | int | None]) -> dict[str, Any]:
    """Summarize event-time delays without treating missing detections as zero."""
    values = sorted(float(value) for value in values if value is not None)
    if not values:
        return {"count": 0, "p50": None, "p95": None, "max": None}
    def percentile(fraction: float) -> float:
        index = min(len(values) - 1, int((len(values) - 1) * fraction))
        return values[index]
    return {"count": len(values), "p50": percentile(0.50), "p95": percentile(0.95), "max": values[-1]}


def correction_metrics(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Report provisional versus corrected event-time decisions for revisions."""
    source = list(rows)
    revised = [row for row in source if int(row.get("revision_count", 0)) > 0]
    provisional = sum(bool(row.get("provisional_candidate")) for row in revised)
    corrected = sum(bool(row.get("corrected_candidate")) for row in revised)
    changed = sum(row.get("provisional_candidate") != row.get("corrected_candidate") for row in revised)
    return {
        "rows": len(source),
        "revised_rows": len(revised),
        "provisional_candidates": provisional,
        "corrected_candidates": corrected,
        "decision_changes": changed,
        "status": "AVAILABLE" if revised else "NO_REVISIONS",
    }
