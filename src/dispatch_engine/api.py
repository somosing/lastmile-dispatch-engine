import hashlib,json,uuid
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import Response
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from sqlalchemy import select,text
from sqlalchemy.exc import IntegrityError
from .schemas import BatchInput
from .storage import Batch, Session
from time import perf_counter

app=FastAPI(title='LastMile Dispatch Engine',version='0.2.0')
requests=Counter('dispatch_http_requests_total','HTTP requests',['method','route','status'])
latency=Histogram('dispatch_http_duration_seconds','HTTP latency',['route'])

@app.middleware('http')
async def correlation(request:Request,call_next):
    request.state.correlation_id=str(uuid.uuid4()); start=perf_counter()
    response=await call_next(request)
    response.headers['X-Correlation-ID']=request.state.correlation_id
    route=getattr(request.scope.get('route'),'path','unmatched')
    requests.labels(request.method,route,str(response.status_code)).inc(); latency.labels(route).observe(perf_counter()-start)
    return response

def view(b):
    return dict(id=b.id,status=b.status,attempts=b.attempts,correlation_id=b.correlation_id,result=b.result,error=b.error,created_at=b.created_at,updated_at=b.updated_at)

@app.post('/v1/dispatch/batches',status_code=202)
def submit(body:BatchInput,request:Request,idempotency_key:str=Header(min_length=1,max_length=128)):
    payload=body.model_dump(mode='json'); fingerprint=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    with Session() as s:
        b=Batch(id=str(uuid.uuid4()),key=idempotency_key,fingerprint=fingerprint,payload=payload,correlation_id=request.state.correlation_id,status='QUEUED')
        s.add(b)
        try: s.commit()
        except IntegrityError:
            s.rollback(); b=s.scalar(select(Batch).where(Batch.key==idempotency_key))
            if b is None: raise
            if b.fingerprint!=fingerprint: raise HTTPException(409,'Idempotency key already used with different payload')
        return view(b)

def get_batch(batch_id):
    with Session() as s:
        b=s.get(Batch,batch_id)
        if b is None: raise HTTPException(404,'Unknown batch')
        return view(b)

@app.get('/v1/dispatch/batches/{batch_id}')
def status(batch_id:str): return get_batch(batch_id)

@app.get('/v1/dispatch/batches/{batch_id}/routes')
def routes(batch_id:str):
    b=get_batch(batch_id)
    if b['status']!='COMPLETED': raise HTTPException(409,'Results not available')
    return {'routes':b['result']['routes'],'dropped':b['result']['dropped']}

@app.get('/v1/dispatch/batches/{batch_id}/kpis')
def kpis(batch_id:str):
    b=get_batch(batch_id)
    if b['status']!='COMPLETED': raise HTTPException(409,'Results not available')
    return {k:v for k,v in b['result'].items() if k not in ('routes','dropped')}

@app.get('/health/live')
def live(): return {'status':'ok'}

@app.get('/health/ready')
def ready():
    try:
        with Session() as s: s.execute(text('SELECT 1 FROM dispatch_batches LIMIT 1'))
    except Exception: raise HTTPException(503,'Database unavailable')
    return {'status':'ready','scope':'durable submission database'}

@app.get('/metrics',include_in_schema=False)
def metrics(): return Response(generate_latest(),media_type=CONTENT_TYPE_LATEST)

# Durable aggregate telemetry avoids process-local worker counters disappearing on restart.
from prometheus_client.core import GaugeMetricFamily
from prometheus_client import REGISTRY
from sqlalchemy import func
class BatchCollector:
    def collect(self):
        with Session() as s:
            counts=s.execute(select(Batch.status,func.count()).group_by(Batch.status)).all()
            results=s.scalars(select(Batch.result).where(Batch.status=='COMPLETED')).all()
        states=GaugeMetricFamily('dispatch_batches','Persisted batch counts',labels=['status'])
        for state,n in counts: states.add_metric([state],n)
        yield states
        yield GaugeMetricFamily('dispatch_mean_sla_ratio','Mean SLA across completed batches',value=sum(r['sla_ratio'] for r in results)/len(results) if results else 0)
        yield GaugeMetricFamily('dispatch_dropped_orders','Dropped orders in persisted results',value=sum(r['dropped_count'] for r in results))
        yield GaugeMetricFamily('dispatch_mean_solver_duration_seconds','Mean persisted solver wall time',value=sum(r['wall_ms'] for r in results)/1000/len(results) if results else 0)
    def describe(self): return []
REGISTRY.register(BatchCollector())
