import hashlib,json,uuid
from contextlib import nullcontext
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import Response, HTMLResponse
from importlib.resources import files
from .tracing import span,capture
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from sqlalchemy import select,text
from sqlalchemy.exc import IntegrityError
from .schemas import BatchInput
from .storage import Batch, Session
from time import perf_counter

app=FastAPI(title='LastMile Dispatch Engine',version='0.3.0')
requests=Counter('dispatch_http_requests_total','HTTP requests',['method','route','status'])
latency=Histogram('dispatch_http_duration_seconds','HTTP latency',['route'])

@app.middleware('http')
async def correlation(request:Request,call_next):
    request.state.correlation_id=str(uuid.uuid4()); start=perf_counter()
    context=nullcontext(None) if request.url.path in ('/metrics','/health/live','/health/ready') else span('http.request', method=request.method)
    with context as trace:
        response=await call_next(request)
        if trace is not None:
            trace.set_attribute('http.status_code',response.status_code)
            trace.set_attribute('http.route',getattr(request.scope.get('route'),'path','unmatched'))
    response.headers['X-Correlation-ID']=request.state.correlation_id
    if request.url.path.startswith(('/v1/auth/', '/v1/organisation/', '/v1/depot')):
        response.headers['Cache-Control']='no-store'
    route=getattr(request.scope.get('route'),'path','unmatched')
    requests.labels(request.method,route,str(response.status_code)).inc(); latency.labels(route).observe(perf_counter()-start)
    return response

def view(b):
    return dict(id=b.id,status=b.status,attempts=b.attempts,correlation_id=b.correlation_id,result=b.result,error=b.error,created_at=b.created_at,updated_at=b.updated_at)

@app.post('/v1/dispatch/batches',status_code=202)
def submit(body:BatchInput,request:Request,idempotency_key:str=Header(min_length=1,max_length=128)):
    excluded=set()
    if body.routing=='approximate': excluded.add('routing')
    if not body.hard_deadlines: excluded.add('hard_deadlines')
    payload=body.model_dump(mode='json',exclude=excluded); fingerprint=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    with Session() as s:
        b=Batch(id=str(uuid.uuid4()),key=idempotency_key,fingerprint=fingerprint,payload=payload,correlation_id=request.state.correlation_id,traceparent=capture().get('traceparent'),status='QUEUED')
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

@app.get('/',response_class=HTMLResponse,include_in_schema=False)
def dashboard():
    return files('dispatch_engine').joinpath('dashboard.html').read_text(encoding='utf-8')

@app.get('/v1/dispatch/batches')
def recent_batches(limit:int=20):
    if not 1<=limit<=100: raise HTTPException(422,'limit must be 1–100')
    with Session() as s:
        batches=s.scalars(select(Batch).order_by(Batch.created_at.desc()).limit(limit)).all()
        return {'batches':[dict(id=b.id,status=b.status,attempts=b.attempts,created_at=b.created_at,orders=len(b.payload['orders']),strategy=b.payload.get('strategy','adaptive')) for b in batches]}

@app.get('/v1/dispatch/batches/{batch_id}/input')
def batch_input(batch_id:str):
    with Session() as s:
        b=s.get(Batch,batch_id)
        if not b: raise HTTPException(404,'Unknown batch')
        return b.payload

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
from prometheus_client.core import GaugeMetricFamily, HistogramMetricFamily
from prometheus_client import REGISTRY
from sqlalchemy import func
class BatchCollector:
    def collect(self):
        with Session() as s:
            counts=s.execute(select(Batch.status,func.count()).group_by(Batch.status)).all()
            duration=Batch.result['wall_ms'].as_float()/1000.0
            completed=Batch.status=='COMPLETED'
            bounds=(0.1,0.25,0.5,1.0,2.0,5.0,10.0,30.0,60.0,120.0)
            row=s.execute(select(func.count(),func.coalesce(func.avg(Batch.result['sla_ratio'].as_float()),0.0),func.coalesce(func.sum(Batch.result['dropped_count'].as_integer()),0),func.coalesce(func.sum(duration),0.0),*(func.count().filter(duration<=b) for b in bounds)).where(completed)).one()
        states=GaugeMetricFamily('dispatch_batches','Persisted batch counts',labels=['status'])
        by_state=dict(counts)
        for state in ('QUEUED','RUNNING','COMPLETED','FAILED'): states.add_metric([state],by_state.get(state,0))
        yield states
        n,sla,dropped,total,*buckets=row
        yield GaugeMetricFamily('dispatch_mean_sla_ratio','Mean SLA across completed batches',value=float(sla))
        yield GaugeMetricFamily('dispatch_dropped_orders','Dropped orders in persisted results',value=int(dropped))
        yield GaugeMetricFamily('dispatch_mean_solver_duration_seconds','Mean persisted solver wall time',value=float(total)/n if n else 0)
        # Durable cumulative histogram, derived in SQL (no worker-local counter loss).
        bucket_values=[(str(b),int(c)) for b,c in zip(bounds,buckets)]+[('+Inf',int(n))]
        yield HistogramMetricFamily('dispatch_solver_duration_seconds','Persisted solver wall time',buckets=bucket_values,sum_value=float(total))
    def describe(self): return []
REGISTRY.register(BatchCollector())
from .delivery import router as delivery_router
app.include_router(delivery_router)
from .operations import router as operations_router
app.include_router(operations_router)
from .warehouse_api import router as warehouse_router
app.include_router(warehouse_router)
from .fleet_api import router as fleet_router
app.include_router(fleet_router)
from .depot import router as depot_router
app.include_router(depot_router)
from fastapi.staticfiles import StaticFiles
from pathlib import Path
app.mount("/ops-assets", StaticFiles(directory=Path(__file__).parent / "ops_dist", check_dir=False), name="ops-assets")

from .identity import router as identity_router
app.include_router(identity_router)

from .tracking import router as tracking_router
app.include_router(tracking_router)
from .forecast import router as forecast_router
app.include_router(forecast_router)


@app.middleware("http")
async def deployment_boundary(request: Request, call_next):
    from .security import allowed_host, configured, mode, service_token_valid
    from fastapi.responses import JSONResponse, RedirectResponse

    path = request.url.path
    if mode() != "local":
        if path != "/health/live" and not configured():
            return JSONResponse({"detail": "Deployment configuration unavailable"}, status_code=503)
        if path not in ("/health/live", "/health/ready") and not allowed_host(request.url.hostname or ""):
            return JSONResponse({"detail": "Host not allowed"}, status_code=400)
        public = ("/v1/auth/", "/v1/organisation/", "/v1/depot/", "/ops-assets/")
        exact = ("/ops", "/driver", "/shop", "/console", "/v1/depot", "/health/live", "/health/ready", "/metrics", "/")
        if path not in exact and not path.startswith(public) and not path.startswith("/v1/dispatch/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        if (path == "/metrics" or path.startswith("/v1/dispatch/")) and not service_token_valid(
            request.headers.get("Authorization", "")
        ):
            return JSONResponse({"detail": "Service credential required"}, status_code=401)
        if path == "/":
            return RedirectResponse("/ops")
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(self)"
    if path in ("/ops", "/driver", "/shop", "/console"):
        scripts = "'self' 'unsafe-inline'" if path in ("/console", "/shop") else "'self'"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src " + scripts +
            "; style-src 'self' 'unsafe-inline'; connect-src 'self'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
    return response
from .grocery import router as grocery_router
app.include_router(grocery_router)
from .resources import router as resources_router
app.include_router(resources_router)


from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler


@app.exception_handler(RequestValidationError)
async def safe_validation(request, exc):
    if request.url.path.startswith(("/v1/auth/", "/v1/organisation/", "/v1/depot/")):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail":"Check the supplied fields and formats"}, status_code=422)
    return await request_validation_exception_handler(request, exc)
