"""HTTP contract checks with an isolated SQLite fixture; Compose tests use PostgreSQL."""
from dataclasses import asdict
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from dispatch_engine.schemas import BatchInput
from dispatch_engine.solver import greedy


@pytest.fixture
def service(tmp_path,monkeypatch):
    monkeypatch.setenv('DATABASE_URL','sqlite+pysqlite:///:memory:')
    monkeypatch.delenv('OTEL_EXPORTER_OTLP_ENDPOINT',raising=False)
    from dispatch_engine import api
    from dispatch_engine.storage import Base
    engine=create_engine(f'sqlite+pysqlite:///{tmp_path / "test.db"}')
    Base.metadata.create_all(engine)
    sessions=sessionmaker(engine,expire_on_commit=False)
    monkeypatch.setattr(api,'Session',sessions)
    with TestClient(api.app) as client:
        yield client,sessions
    engine.dispose()


def body():
    return {'depot':[50.94,6.96],'orders':[{'id':'one','lat':50.941,'lon':6.96,'grams':12000,'crates':2}], 'vehicles':[{'id':'van','grams':600000,'crates':60}], 'strategy':'greedy'}


def test_contract_and_dashboard(service):
    client,_=service
    response=client.get('/')
    assert response.status_code==200 and 'Dispatch result' in response.text
    assert client.get('/health/live').status_code==200
    assert client.get('/health/ready').status_code==200
    assert client.post('/v1/dispatch/batches',json=body()).status_code==422
    headers={'Idempotency-Key':'fixture-key'}
    a=client.post('/v1/dispatch/batches',json=body(),headers=headers)
    b=client.post('/v1/dispatch/batches',json={**body(),'routing':'approximate'},headers=headers)
    assert a.status_code==b.status_code==202 and a.json()['id']==b.json()['id']
    assert a.headers.get('x-correlation-id')==a.json()['correlation_id']
    assert client.post('/v1/dispatch/batches',json={**body(),'budget_ms':1234},headers=headers).status_code==409
    bid=a.json()['id']; path='/v1/dispatch/batches/'+bid
    assert client.get(path).json()['status']=='QUEUED'
    assert client.get(path+'/routes').status_code==409
    assert client.get(path+'/input').json()['orders'][0]['id']=='one'
    assert client.get('/v1/dispatch/batches').json()['batches'][0]['id']==bid
    assert client.get('/v1/dispatch/batches?limit=0').status_code==422
    assert client.get('/v1/dispatch/batches/unknown').status_code==404


def test_durable_metrics_and_completed_result(service):
    client,sessions=service
    from dispatch_engine.storage import Batch
    b=client.post('/v1/dispatch/batches',json=body(),headers={'Idempotency-Key':'completed'}).json()
    r=greedy(BatchInput.model_validate(body()).problem())
    with sessions.begin() as s:
        row=s.get(Batch,b['id']); row.status='COMPLETED'; row.attempts=1
        row.result={**asdict(r),'wall_ms':750.0,'dropped_count':len(r.dropped)}
    path='/v1/dispatch/batches/'+b['id']
    assert client.get(path+'/routes').json()['routes'][0]['stops'][0]['order_id']=='one'
    assert client.get(path+'/kpis').json()['wall_ms']==750
    m=client.get('/metrics')
    assert m.status_code==200
    assert 'dispatch_batches{status="COMPLETED"} 1.0' in m.text
    assert 'dispatch_solver_duration_seconds_count 1.0' in m.text
    assert 'dispatch_solver_duration_seconds_sum 0.75' in m.text


def test_http_trace_is_persisted(service,monkeypatch):
    from dispatch_engine import tracing
    from dispatch_engine.storage import Batch
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    client,sessions=service
    monkeypatch.setenv('OTEL_EXPORTER_OTLP_ENDPOINT','http://unused.invalid:4318')
    provider=TracerProvider(); exporter=InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(tracing,'_tracer',provider.get_tracer('test'))
    b=client.post('/v1/dispatch/batches',json=body(),headers={'Idempotency-Key':'traced'}).json()
    with sessions() as s:
        parent=s.get(Batch,b['id']).traceparent
    assert parent and parent.startswith('00-')
    span=exporter.get_finished_spans()[0]
    assert parent.split('-')[1]==f'{span.context.trace_id:032x}'
    assert parent.split('-')[2]==f'{span.context.span_id:016x}'
    provider.shutdown()
