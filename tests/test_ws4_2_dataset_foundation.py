import copy
from datetime import datetime, timedelta, timezone
from scripts.ws4_2_dataset_foundation import (baseline_alignment, confusion_metrics, generate_dataset, ground_truth_record, scenario, split_manifest, temporal_split, validate_ground_truth)


def row(i, entity="SYSTEM", quality=None):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=i * 15)
    end = start + timedelta(minutes=15)
    return {"observation_id":str(i),"entity_type":entity,"entity_id":entity,"window_start":start.isoformat(),"window_end":end.isoformat(),"feature_schema_version":"ws4.1.sql.v1","source_reference":"sql","data_quality":quality or {"coverage_status":"OBSERVED","sample_status":"SUFFICIENT","is_imputed":False,"excluded_invalid_rows":0},"features":{"total_calls":10,"connected_calls":5,"technical_failures":1,"business_failures":1,"unknown_results":0,"avg_duration_seconds":10}}


def test_reproducible_generation_and_provenance():
    rows=[row(0),row(1)]; a,_=generate_dataset(rows,source_snapshot="s",config={"x":1}); b,_=generate_dataset(rows,source_snapshot="s",config={"x":1}); assert a==b and a[0]["dataset_id"]


def test_excludes_missing_imputed_invalid():
    rows=[row(0),row(1,quality={"coverage_status":"MISSING","sample_status":"INSUFFICIENT_SAMPLE","is_imputed":False}),row(2,quality={"coverage_status":"INSUFFICIENT_COVERAGE","sample_status":"INSUFFICIENT_SAMPLE","is_imputed":True}),row(3,quality={"coverage_status":"OBSERVED","sample_status":"SUFFICIENT","is_imputed":False,"excluded_invalid_rows":1})]
    eligible, report=generate_dataset(rows,source_snapshot="s",config={}); assert len(eligible)==1 and report["manifest"]["excluded_count"]==3


def test_temporal_split_no_leakage():
    splits=temporal_split([row(0),row(1),row(2),row(3),row(4)]); assert split_manifest(splits)["pass"]


def test_unknown_and_conflicting_ground_truth():
    labels=[ground_truth_record("1","SYSTEM","SYSTEM","UNKNOWN","synthetic"),ground_truth_record("1","SYSTEM","SYSTEM","ANOMALY","review",reviewer="r")]; result=validate_ground_truth(labels); assert result["unknown"]==1 and result["conflicts"]==["1"]


def test_scenario_is_deterministic_and_does_not_mutate_source():
    source=[row(0),row(1)]; original=copy.deepcopy(source); changed,manifest=scenario(source,scenario_id="s",scenario_type="traffic_increase",entity_type="SYSTEM",entity_id="SYSTEM",start=source[0]["window_start"],end=source[1]["window_end"],factor=2); assert source==original and changed[0]["features"]["total_calls"]==20 and manifest["modified_count"]==2


def test_metrics_undefined_and_baseline_alignment():
    assert confusion_metrics(["UNKNOWN"],["ANOMALY"])["precision"] is None
    assert baseline_alignment([row(0)],{})[0]["alignment_status"]=="BASELINE_MISSING"
