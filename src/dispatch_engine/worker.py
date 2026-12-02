import os,uuid,logging,json
from dataclasses import asdict
from datetime import timedelta
from time import perf_counter,sleep
from celery import Celery
from sqlalchemy import select,or_,and_
from .storage import Batch,Session,now
from .schemas import BatchInput
from .solver import greedy,optimize,adaptive

app=Celery('dispatch',broker=os.getenv('REDIS_URL','redis://localhost:6379/0'))
app.conf.update(task_ignore_result=True,task_acks_late=True,task_reject_on_worker_lost=True,worker_prefetch_multiplier=1,task_time_limit=100,task_soft_time_limit=90,broker_connection_retry_on_startup=True,broker_transport_options={'visibility_timeout':180})
MAX_ATTEMPTS=3
log=logging.getLogger(__name__)

@app.task(name='dispatch.solve')
def solve(batch_id):
    token=str(uuid.uuid4())
    with Session.begin() as s:
        b=s.scalar(select(Batch).where(Batch.id==batch_id).with_for_update())
        if not b or b.status!='QUEUED': return
        b.status='RUNNING'; b.attempts+=1; b.token=token; b.lease_until=now()+timedelta(seconds=120)
        payload=b.payload; correlation=b.correlation_id
    start=perf_counter()
    try:
        body=BatchInput.model_validate(payload); p=body.problem()
        result=greedy(p) if body.strategy=='greedy' else (adaptive if body.strategy=='adaptive' else optimize)(p,body.budget_ms)
        data=asdict(result); data['wall_ms']=round((perf_counter()-start)*1000,3); data['dropped_count']=len(result.dropped)
        with Session.begin() as s:
            b=s.scalar(select(Batch).where(Batch.id==batch_id).with_for_update())
            if b and b.status=='RUNNING' and b.token==token:
                b.result=data; b.status='COMPLETED'; b.token=None; b.lease_until=None; b.error=None
        log.info(json.dumps({'event':'solver_completed','batch_id':batch_id,'correlation_id':correlation,'wall_ms':data['wall_ms']}))
    except Exception as exc:
        log.exception('solver failed batch=%s correlation=%s',batch_id,correlation)
        with Session.begin() as s:
            b=s.scalar(select(Batch).where(Batch.id==batch_id).with_for_update())
            if b and b.status=='RUNNING' and b.token==token:
                b.status='FAILED' if b.attempts>=MAX_ATTEMPTS else 'QUEUED'; b.error=type(exc).__name__; b.token=None; b.lease_until=None; b.next_publish=now()+timedelta(seconds=2**b.attempts)

def relay_once():
    """Durable job-intent row acts as outbox; duplicate publication is safe."""
    with Session.begin() as s:
        stale=s.scalars(select(Batch).where(Batch.status=='RUNNING',Batch.lease_until<now()).with_for_update(skip_locked=True).limit(100)).all()
        for b in stale:
            b.status='FAILED' if b.attempts>=MAX_ATTEMPTS else 'QUEUED'; b.token=None; b.lease_until=None; b.error='worker lease expired'; b.next_publish=now()
    with Session.begin() as s:
        queued=s.scalars(select(Batch).where(Batch.status=='QUEUED',Batch.next_publish<=now()).order_by(Batch.next_publish).with_for_update(skip_locked=True).limit(20)).all()
        for b in queued:
            solve.apply_async(args=[b.id],retry=False)
            b.next_publish=now()+timedelta(seconds=30)

def relay():
    logging.basicConfig(level=logging.INFO)
    while True:
        try: relay_once()
        except Exception: log.exception('relay retry')
        sleep(1)

if __name__=='__main__': relay()
