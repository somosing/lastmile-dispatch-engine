"""Trace-context propagation without contacting a collector."""
from dispatch_engine import tracing
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter


def test_trace_context_survives_queue_boundary(monkeypatch):
    monkeypatch.setenv('OTEL_EXPORTER_OTLP_ENDPOINT','http://unused.invalid:4318')
    provider=TracerProvider(); exporter=InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(tracing,'_tracer',provider.get_tracer('test'))
    with tracing.span('http.request'):
        persisted=tracing.capture()
    with tracing.span('dispatch.publish',parent=persisted):
        message_headers=tracing.capture()
    with tracing.span('dispatch.solve',parent=message_headers):
        with tracing.span('optimizer.search'):
            pass
    spans={s.name:s for s in exporter.get_finished_spans()}
    assert len({s.context.trace_id for s in spans.values()})==1
    assert spans['dispatch.publish'].parent.span_id==spans['http.request'].context.span_id
    assert spans['dispatch.solve'].parent.span_id==spans['dispatch.publish'].context.span_id
    assert spans['optimizer.search'].parent.span_id==spans['dispatch.solve'].context.span_id
    provider.shutdown()
