"""WS4.5 HST vs real statistical baseline comparison report."""
from __future__ import annotations
import argparse, json
from collections import Counter
from pathlib import Path
from scripts.ws4_2_dataset_foundation import scenario
from scripts.ws4_3_hst_offline import run_prequential

def load(path): return [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()]

def compare(hst_path, baseline_path, dataset_path, out_dir):
    hst={r['observation_id']:r for r in load(hst_path)}; base={r['observation_id']:r for r in load(baseline_path)}; dataset=load(dataset_path)
    rows=[]; by_entity=Counter(); entity_agreements={}; agreements=Counter(); disagreements=[]
    for row in dataset:
        h=hst.get(row['observation_id']); b=base.get(row['observation_id']); status='ALIGNED' if h and b and h.get('entity_type')==b.get('entity_type') and h.get('entity_id')==b.get('entity_id') and h.get('window_start')==b.get('window_start') and h.get('window_size_minutes')==b.get('window_size_minutes') and h.get('feature_schema_version')==b.get('feature_schema_version') and b.get('dataset_id')==row.get('dataset_id') else 'BASELINE_MISSING'
        if status!='ALIGNED': rows.append({'observation_id':row['observation_id'],'entity_type':row['entity_type'],'entity_id':row['entity_id'],'window_start':row['window_start'],'status':status,'hst_prediction':h.get('prediction') if h else None,'baseline_score':None}); continue
        h_anomaly=h.get('prediction')=='ANOMALY'; b_candidate=b.get('statistical_result',{}).get('candidate_status') in {'CANDIDATE','CANDIDATE_LOCALIZED_DEGRADATION','PERSISTENT_CANDIDATE'}
        agreement='AGREE_ANOMALY' if h_anomaly and b_candidate else 'AGREE_NORMAL' if not h_anomaly and not b_candidate else 'DISAGREE'
        agreements[agreement]+=1; entity_key=f"{row['entity_type']}:{row['entity_id']}"; by_entity[entity_key]+=1; entity_agreements.setdefault(entity_key,Counter())[agreement]+=1
        item={'observation_id':row['observation_id'],'entity_type':row['entity_type'],'entity_id':row['entity_id'],'window_start':row['window_start'],'status':'ALIGNED','agreement':agreement,'hst_score':h.get('score'),'hst_prediction':h.get('prediction'),'baseline_score':b.get('baseline_score'),'baseline_candidate':b_candidate}
        rows.append(item)
        if agreement=='DISAGREE': disagreements.append(item)
    report={'dataset_rows':len(dataset),'hst_rows':len(hst),'baseline_rows':len(base),'aligned_count':sum(v for v in agreements.values())+len([r for r in rows if r['status']=='ALIGNED' and 'agreement' not in r]),'missing_baseline_count':sum(r['status']=='BASELINE_MISSING' for r in rows),'agreement_counts':dict(agreements),'disagreement_count':len(disagreements),'entity_aligned_counts':dict(by_entity),'entity_agreement_counts':{key:dict(value) for key,value in entity_agreements.items()},'ground_truth':{'status':'UNAVAILABLE','reason':'trusted historical labels are unavailable'},'synthetic_separate':True}
    out=Path(out_dir); out.mkdir(parents=True,exist_ok=True); (out/'comparison_rows.jsonl').write_text(''.join(json.dumps(r,sort_keys=True)+'\n' for r in rows)); (out/'comparison_report.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    return report

def main():
    p=argparse.ArgumentParser(); p.add_argument('--hst',required=True); p.add_argument('--baseline',required=True); p.add_argument('--dataset',required=True); p.add_argument('--output-dir',required=True); a=p.parse_args(); print(json.dumps(compare(a.hst,a.baseline,a.dataset,a.output_dir),sort_keys=True))
if __name__=='__main__': main()
