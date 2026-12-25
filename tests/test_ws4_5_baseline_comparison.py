import json
from scripts.ws4_5_baseline_comparison import compare

def test_comparison_distinguishes_missing_and_agreement(tmp_path):
    row={'observation_id':'o1','entity_type':'SYSTEM','entity_id':'SYSTEM','window_start':'2026-01-01T00:00:00+00:00','window_size_minutes':15,'feature_schema_version':'ws4.1.sql.v1','dataset_id':'d'}
    (tmp_path/'d.jsonl').write_text(json.dumps(row)+'\n'); (tmp_path/'h.jsonl').write_text(json.dumps({**row,'prediction':'NO_THRESHOLD','score':0.1})+'\n'); (tmp_path/'b.jsonl').write_text(json.dumps({**row,'baseline_score':0.0,'statistical_result':{'candidate_status':'OBSERVED_NORMAL'}})+'\n')
    report=compare(str(tmp_path/'h.jsonl'),str(tmp_path/'b.jsonl'),str(tmp_path/'d.jsonl'),str(tmp_path/'o')); assert report['aligned_count']==1 and report['missing_baseline_count']==0 and report['agreement_counts']['AGREE_NORMAL']==1
