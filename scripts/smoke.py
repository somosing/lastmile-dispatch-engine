"""Exercise real HTTP -> PostgreSQL -> Redis -> Celery -> PostgreSQL."""
import json,time,uuid,urllib.request,urllib.error,os
base=os.getenv('API_URL','http://localhost:8000')
def call(path,body=None,key=None):
    headers={'Content-Type':'application/json'}
    if key: headers['Idempotency-Key']=key
    req=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
    with urllib.request.urlopen(req,timeout=10) as r: return json.load(r)
for i in range(60):
    try: call('/health/ready'); break
    except (OSError,urllib.error.URLError): time.sleep(1)
else: raise RuntimeError('API not ready')
p={'depot':[50.94,6.96],'orders':[{'id':str(i),'lat':50.94+i*.001,'lon':6.96,'grams':12000,'crates':2} for i in range(10)],'vehicles':[{'id':'van','grams':600000,'crates':60}], 'budget_ms':1000}
key=str(uuid.uuid4()); path='/v1/dispatch/batches'; a=call(path,p,key); b=call(path,p,key); assert a['id']==b['id']; bid=a['id']
try: call(path,{**p,'budget_ms':2000},key)
except urllib.error.HTTPError as e: assert e.code==409
else: raise AssertionError('Expected conflict')
for i in range(120):
    b=call(path+'/'+bid)
    if b['status']=='COMPLETED': break
    if b['status']=='FAILED': raise RuntimeError(b)
    time.sleep(1)
else: raise RuntimeError('job timed out')
assert b['attempts']==1 and b['result']['dropped_count']==0
assert len(call(path+'/'+bid+'/routes')['routes'][0]['stops'])==10
print(json.dumps(call(path+'/'+bid+'/kpis'),indent=2)); print('PASS: end-to-end + idempotency + conflict')
