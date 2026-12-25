import json, sqlite3, shutil
from datetime import datetime, timezone
from pathlib import Path
from streaming.live_stateful_aggregation import aggregate_mapper
from streaming.redis_stream_source import RedisCDREnvelope
from streaming.shadow_store import ShadowObservationStore

root=Path('p1_7_evidence/replay-fixture-20261216-01'); shutil.rmtree(root,ignore_errors=True); (root/'output').mkdir(parents=True); (root/'checkpoint').mkdir()
def cdr(i,t,code='ANSWERED',carrier='VIETTEL'):
 s=datetime.fromisoformat(t); e=s.replace(second=s.second+1)
 return {'call_id':i,'start_time':s.isoformat(),'end_time':e.isoformat(),'duration':1,'result_code':code,'carrier':carrier,'employee_id':1,'campaign_id':1}
def env(i,t,code='ANSWERED'):
 return RedisCDREnvelope('p1_7_fixture','bytewax_p1_7_fixture','fixture',f'{i}-0',cdr(i,t,code),datetime.now(timezone.utc))
state=None; allobs=[]
# Events: first window, later event advances watermark, late event corrects original window, duplicate replay.
for item in [env(1,'2027-01-01T10:00:00+00:00'),env(2,'2027-01-01T10:20:00+00:00'),env(3,'2027-01-01T10:05:00+00:00','503_CONGESTION'),env(3,'2027-01-01T10:05:00+00:00','503_CONGESTION')]:
 state, outputs=aggregate_mapper(state,item)
 for out in outputs:
  allobs.extend(out['observations'])
classes={}
for o in allobs: classes[o.get('classification',o.get('kind'))]=classes.get(o.get('classification',o.get('kind')),0)+1
store=ShadowObservationStore(root/'output/shadow.sqlite3')
for o in allobs: store.put(o,source_message_id='fixture',written_at=datetime.now(timezone.utc).isoformat())
rows=store.latest(limit=10000); store.close()
report={'fixture':'p1_7_fixture','input_events':4,'expected_duplicate':True,'output_observations':len(allobs),'classifications':classes,'stored_rows':len(rows),'finalized_rows':sum(bool(o.get('finalized')) for o in rows),'status':'PASS' if classes.get('FINALIZED',0)>0 and classes.get('LATE_CORRECTION',0)>0 and classes.get('PROVISIONAL',0)>0 else 'BLOCKED'}
(root/'replay_report.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
