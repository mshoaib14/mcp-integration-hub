"""OpenTelemetry tracing and metrics.

With no exporter endpoint configured the SDK providers still run (spans get
real trace ids for correlation) but nothing is exported. Attributes carry ids,
names and outcomes only: never tokens, arguments or tool output.
"""

from dataclasses import dataclass

from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.metrics import Counter, Histogram, UpDownCounter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

INSTRUMENTATION_NAME = "mcp_hub"


@dataclass(frozen=True)
class HubMetrics:
    requests: Counter
    tool_invocations: Counter
    tool_duration_ms: Histogram
    connection_failures: Counter
    authentication_failures: Counter
    authorization_denials: Counter
    retries: Counter
    timeouts: Counter
    active_connections: UpDownCounter


def build_metrics() -> HubMetrics:
    meter = metrics.get_meter(INSTRUMENTATION_NAME)
    return HubMetrics(
        requests=meter.create_counter("mcp_hub.api.requests", description="API requests"),
        tool_invocations=meter.create_counter("mcp_hub.tool.invocations", description="Tool calls by outcome"),
        tool_duration_ms=meter.create_histogram("mcp_hub.tool.duration", unit="ms"),
        connection_failures=meter.create_counter("mcp_hub.connection.failures"),
        authentication_failures=meter.create_counter("mcp_hub.auth.failures"),
        authorization_denials=meter.create_counter("mcp_hub.authorization.denials"),
        retries=meter.create_counter("mcp_hub.tool.retries"),
        timeouts=meter.create_counter("mcp_hub.tool.timeouts"),
        active_connections=meter.create_up_down_counter("mcp_hub.connections.active"),
    )


def configure_telemetry(service_name: str, exporter_endpoint: str | None) -> None:
    resource = Resource.create({"service.name": service_name})
    tracer_provider = TracerProvider(resource=resource)
    readers = []
    if exporter_endpoint:
        endpoint = exporter_endpoint.rstrip("/")
        tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(f"{endpoint}/v1/traces")))
        readers.append(PeriodicExportingMetricReader(OTLPMetricExporter(f"{endpoint}/v1/metrics")))
    trace.set_tracer_provider(tracer_provider)
    metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=readers))


def tracer() -> trace.Tracer:
    return trace.get_tracer(INSTRUMENTATION_NAME)
