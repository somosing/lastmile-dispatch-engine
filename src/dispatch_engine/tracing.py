"""Small explicit OTLP tracing boundary; initialize only in the executing process."""
import os
from contextlib import contextmanager

_tracer = None


def _get_tracer():
    global _tracer
    if not os.getenv('OTEL_EXPORTER_OTLP_ENDPOINT'):
        return None
    if _tracer is None:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        provider = TracerProvider(resource=Resource.create({'service.name': os.getenv('OTEL_SERVICE_NAME', 'dispatch')}))
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(timeout=5)))
        trace.set_tracer_provider(provider)
        _tracer = trace.get_tracer('dispatch-engine')
    return _tracer


@contextmanager
def span(name, parent=None, **attributes):
    tracer = _get_tracer()
    if tracer is None:
        yield None
        return
    from opentelemetry.propagate import extract
    context = extract(parent) if parent else None
    with tracer.start_as_current_span(name, context=context, attributes=attributes) as current:
        yield current


def capture():
    if not os.getenv('OTEL_EXPORTER_OTLP_ENDPOINT'):
        return {}
    from opentelemetry.propagate import inject
    carrier = {}
    inject(carrier)
    return {k: v for k, v in carrier.items() if k == 'traceparent'}
