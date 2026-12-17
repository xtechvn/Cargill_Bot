"""LangSmith / OpenTelemetry tùy chọn qua env."""

from __future__ import annotations

import os

from cuong_agent.config import Settings
from cuong_agent.observability.logging_setup import get_logger

log = get_logger("cuong_agent.tracing")


def setup_tracing(settings: Settings | None = None) -> None:
    cfg = settings or Settings()

    if cfg.langsmith_tracing:
        os.environ.setdefault("LANGCHAIN_TRACING_V2", "true")
        log.info("langsmith_tracing_enabled")

    endpoint = cfg.otel_exporter_otlp_endpoint
    if not endpoint:
        return

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        resource = Resource.create({"service.name": "cuong-agent"})
        provider = TracerProvider(resource=resource)
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
        trace.set_tracer_provider(provider)
        log.info("otel_tracing_enabled", endpoint=endpoint)
    except Exception as exc:
        log.warning("otel_setup_failed", error=str(exc))
