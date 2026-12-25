import os
from datetime import datetime, timezone
import psycopg2, redis

STREAM=os.getenv('FIXTURE_STREAM','p1_7_fixture_20261216_01')
start='2027-01-13 15:15:00'; end='2027-01-13 15:30:00'
r=redis.Redis(host='127.0.0.1',port=6380,decode_responses=True)
r.delete(STREAM)
conn=psycopg2.connect(host='127.0.0.1',port=5433,dbname='scc_calls',user='postgres',password='postgrespassword')
with conn.cursor() as c:
 c.execute('''SELECT call_id,start_time,end_time,duration,result_code,carrier,employee_id FROM public.calls_stream WHERE start_time >= %s AND start_time < %s ORDER BY start_time,call_id''',(start,end))
 rows=c.fetchall()
for row in rows:
 keys=['call_id','start_time','end_time','duration','result_code','carrier','employee_id']
 payload={k:'' if v is None else str(v) for k,v in zip(keys,row)}
 payload['campaign_id']=''
 r.xadd(STREAM,payload)
# Sentinel after the fixed window advances the event-time watermark.
sentinel={'call_id':'999999001','start_time':'2027-01-13 15:45:00+00:00','end_time':'2027-01-13 15:45:01+00:00','duration':'1','result_code':'ANSWERED','carrier':'VIETTEL','employee_id':'1','campaign_id':'1'}
r.xadd(STREAM,sentinel)
print({'stream':STREAM,'raw_rows':len(rows),'sentinel':True,'entries':r.xlen(STREAM)})
