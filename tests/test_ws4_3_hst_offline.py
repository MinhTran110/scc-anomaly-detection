from scripts.ws4_3_hst_offline import HSTEnsemble, baseline_adapter, evaluate_labeled, run_prequential


def row(i, entity="SYSTEM"):
    return {"observation_id":str(i),"entity_type":entity,"entity_id":entity,"window_start":f"2026-01-01T00:{i*15:02d}:00+00:00","window_end":f"2026-01-01T00:{i*15+15:02d}:00+00:00","window_size_minutes":15,"feature_schema_version":"ws4.1.sql.v1","source_reference":"sql","data_quality":{"is_imputed":False},"features":{"total_calls":10+i,"answered_calls":4,"connected_calls":5,"technical_failures":1,"business_failures":1,"unknown_results":0,"technical_failure_rate":.1,"connection_rate":.5,"avg_duration_seconds":10,"employee_count":1}}


def test_prequential_scores_before_update_and_is_reproducible():
    config={"trees":3,"depth":4,"seed":0,"feature_order":(),"experiment_id":"x"}
    a=run_prequential([row(0),row(1)],config=config); b=run_prequential([row(0),row(1)],config=config)
    assert a==b and a[0]["status"]=="WARMUP" and a[1]["status"]=="WARMUP"


def test_imputed_is_unscored_and_baseline_alignment_is_explicit():
    r=row(0); r["data_quality"]["is_imputed"]=True
    output=run_prequential([r],config={"trees":2,"depth":2,"seed":0,"feature_order":(),"experiment_id":"x"})
    assert output[0]["status"]=="UNSCORED"
    assert baseline_adapter(output,{})[0]["baseline_alignment_status"]=="BASELINE_MISSING"


def test_input_schema_rejects_feature_drift():
    from scripts.ws4_3_hst_offline import validate_input_schema
    r=row(0); r["features"].pop("employee_count")
    assert not validate_input_schema([r])["pass"]


def test_no_real_labels_means_unavailable_metrics():
    assert evaluate_labeled(["UNKNOWN"],["ANOMALY"])["status"]=="UNAVAILABLE"
