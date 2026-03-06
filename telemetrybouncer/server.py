"""
Telemetry Bouncer - OTLP gRPC Proxy Server.

Canonical runtime. Receives OTLP/gRPC traces, applies SmartBouncer decisions,
forwards survivors upstream. Serves dashboard and stats API on HTTP.

Supported protocols:
  - OTLP/gRPC on configurable port (default 4317) - traces filtered, logs/metrics pass-through
  - HTTP dashboard + stats API on configurable port (default 9090)

Logs and metrics are currently passed through unfiltered. Only trace spans are
subject to SmartBouncer decisions.
"""

import os
import signal
import sys
import threading
import time
from concurrent import futures
from pathlib import Path

from telemetrybouncer.config import BouncerConfig, load_config, ConfigError
from telemetrybouncer.engine import SmartBouncer, Decision, SpanContext

# Lazy imports for optional heavy deps
grpc = None
trace_service_pb2 = None
trace_service_pb2_grpc = None
logs_service_pb2 = None
logs_service_pb2_grpc = None
metrics_service_pb2 = None
metrics_service_pb2_grpc = None
trace_pb2 = None
Flask = None
prometheus_client = None


def _import_grpc():
    global grpc, trace_service_pb2, trace_service_pb2_grpc
    global logs_service_pb2, logs_service_pb2_grpc
    global metrics_service_pb2, metrics_service_pb2_grpc
    global trace_pb2

    import grpc as _grpc
    grpc = _grpc

    from opentelemetry.proto.collector.trace.v1 import (
        trace_service_pb2 as _ts_pb2,
        trace_service_pb2_grpc as _ts_grpc,
    )
    trace_service_pb2 = _ts_pb2
    trace_service_pb2_grpc = _ts_grpc

    from opentelemetry.proto.collector.logs.v1 import (
        logs_service_pb2 as _ls_pb2,
        logs_service_pb2_grpc as _ls_grpc,
    )
    logs_service_pb2 = _ls_pb2
    logs_service_pb2_grpc = _ls_grpc

    from opentelemetry.proto.collector.metrics.v1 import (
        metrics_service_pb2 as _ms_pb2,
        metrics_service_pb2_grpc as _ms_grpc,
    )
    metrics_service_pb2 = _ms_pb2
    metrics_service_pb2_grpc = _ms_grpc

    from opentelemetry.proto.trace.v1 import trace_pb2 as _t_pb2
    trace_pb2 = _t_pb2


def _import_flask():
    global Flask
    from flask import Flask as _Flask
    Flask = _Flask


def _import_prometheus():
    global prometheus_client
    import prometheus_client as _pc
    prometheus_client = _pc


# Prometheus metrics (initialized lazily)
_metrics = {}


def _init_prometheus():
    _import_prometheus()
    _metrics["spans_received"] = prometheus_client.Counter(
        'bouncer_spans_received_total', 'Total spans received')
    _metrics["spans_passed"] = prometheus_client.Counter(
        'bouncer_spans_passed_total', 'Spans passed through', ['reason'])
    _metrics["spans_dropped"] = prometheus_client.Counter(
        'bouncer_spans_dropped_total', 'Spans dropped', ['reason'])
    _metrics["effective_rate"] = prometheus_client.Gauge(
        'bouncer_effective_sample_rate', 'Effective sample rate')
    _metrics["reduction_percent"] = prometheus_client.Gauge(
        'bouncer_reduction_percent', 'Percentage of telemetry reduced')
    _metrics["decision_latency"] = prometheus_client.Histogram(
        'bouncer_decision_latency_seconds', 'Decision latency',
        buckets=[.0001, .0005, .001, .005, .01, .05, .1])


DASHBOARD_HTML = """<!DOCTYPE html>
<html>
<head>
    <title>Telemetry Bouncer</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { background: #0a0a0a; color: #e0e0e0; font-family: 'SF Mono', 'Cascadia Code', 'Consolas', monospace; padding: 20px; }
        h1 { text-align: center; margin-bottom: 5px; color: #4ade80; }
        .subtitle { text-align: center; color: #666; margin-bottom: 30px; font-size: 0.9rem; }
        .grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 15px; margin-bottom: 30px; }
        .card { background: #1a1a1a; border: 1px solid #333; border-radius: 8px; padding: 20px; }
        .card.highlight { border-color: #4ade80; }
        .label { color: #888; font-size: 0.75rem; text-transform: uppercase; letter-spacing: 1px; }
        .value { font-size: 2rem; font-weight: 600; margin-top: 5px; }
        .value.green { color: #4ade80; }
        .value.yellow { color: #fbbf24; }
        .section { margin-bottom: 30px; }
        .section h2 { color: #4ade80; margin-bottom: 15px; font-size: 1rem; }
        table { width: 100%; border-collapse: collapse; }
        th, td { text-align: left; padding: 10px; border-bottom: 1px solid #222; }
        th { color: #888; font-weight: normal; font-size: 0.8rem; }
        .badge { display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 0.75rem; }
        .badge.pass { background: #166534; color: #4ade80; }
        .badge.sample { background: #854d0e; color: #fbbf24; }
        .badge.drop { background: #7f1d1d; color: #f87171; }
        .guarantees { background: #1a1a1a; border: 1px solid #166534; border-radius: 8px; padding: 20px; margin-bottom: 30px; }
        .guarantees h3 { color: #4ade80; margin-bottom: 10px; }
        .guarantees ul { list-style: none; }
        .guarantees li { padding: 5px 0; color: #888; }
        .guarantees li:before { content: "* "; color: #4ade80; }
        .footer { text-align: center; color: #444; font-size: 0.8rem; padding-top: 20px; border-top: 1px solid #222; }
        @media (max-width: 700px) { .grid { grid-template-columns: repeat(2, 1fr); } }
    </style>
</head>
<body>
    <h1>TELEMETRY BOUNCER</h1>
    <p class="subtitle">Production-Grade Telemetry Filtering</p>

    <div class="guarantees">
        <h3>Guarantees</h3>
        <ul>
            <li>100% of errors kept</li>
            <li>100% of slow requests (>1s) kept</li>
            <li>First occurrence of any pattern kept</li>
            <li>Trace context preserved</li>
            <li>Never below 1% sampling for any pattern</li>
        </ul>
    </div>

    <div class="grid">
        <div class="card"><div class="label">Spans Processed</div><div class="value" id="total">0</div></div>
        <div class="card highlight"><div class="label">Kept</div><div class="value green" id="kept">0</div></div>
        <div class="card"><div class="label">Reduced</div><div class="value yellow" id="reduced">0</div></div>
        <div class="card highlight"><div class="label">Reduction</div><div class="value green" id="rate">0%</div></div>
    </div>

    <div class="grid">
        <div class="card"><div class="label">PASS (Always)</div><div class="value" id="pass">0</div></div>
        <div class="card"><div class="label">SAMPLE (Adaptive)</div><div class="value" id="sample">0</div></div>
        <div class="card"><div class="label">SUMMARIZE (Reduced)</div><div class="value" id="summarize">0</div></div>
        <div class="card"><div class="label">DROP (Garbage)</div><div class="value" id="drop">0</div></div>
    </div>

    <div class="section">
        <h2>> TOP PATTERNS</h2>
        <table>
            <thead><tr><th>Pattern</th><th>Count</th><th>Kept</th><th>Rate</th><th>Errors</th></tr></thead>
            <tbody id="patterns"></tbody>
        </table>
    </div>

    <div class="footer">
        <p>You own the data. Not Datadog. Not New Relic. Not Grafana Cloud. Not us. YOU.</p>
    </div>

    <script>
        async function update() {
            try {
                const resp = await fetch('/api/stats');
                const data = await resp.json();

                document.getElementById('total').textContent = (data.total_processed || 0).toLocaleString();
                document.getElementById('kept').textContent = (data.actual.kept || 0).toLocaleString();
                document.getElementById('reduced').textContent = (data.actual.dropped || 0).toLocaleString();
                document.getElementById('rate').textContent = (data.reduction_percent || 0).toFixed(1) + '%';

                document.getElementById('pass').textContent = data.decisions.PASS || 0;
                document.getElementById('sample').textContent = data.decisions.SAMPLE || 0;
                document.getElementById('summarize').textContent = data.decisions.SUMMARIZE || 0;
                document.getElementById('drop').textContent = data.decisions.DROP || 0;

                const tbody = document.getElementById('patterns');
                tbody.innerHTML = (data.top_patterns || []).map(p =>
                    '<tr>' +
                    '<td>' + p.pattern + '</td>' +
                    '<td>' + p.count.toLocaleString() + '</td>' +
                    '<td>' + p.kept.toLocaleString() + '</td>' +
                    '<td><span class="badge ' + (p.sample_rate === '100.0%' ? 'pass' : 'sample') + '">' + p.sample_rate + '</span></td>' +
                    '<td>' + p.error_rate + '</td>' +
                    '</tr>'
                ).join('');
            } catch (e) {
                console.error('Stats fetch failed:', e);
            }
        }
        setInterval(update, 2000);
        update();
    </script>
</body>
</html>"""


def create_app(bouncer: SmartBouncer) -> "Flask":
    """Create Flask app for dashboard and stats API."""
    _import_flask()

    app = Flask(__name__)

    @app.route('/')
    def dashboard():
        return DASHBOARD_HTML, 200, {'Content-Type': 'text/html'}

    @app.route('/api/stats')
    def api_stats():
        import json
        stats = bouncer.get_stats()
        return json.dumps(stats), 200, {'Content-Type': 'application/json'}

    @app.route('/health')
    def health():
        import json
        stats = bouncer.get_stats()
        return json.dumps({
            "status": "healthy",
            "uptime_seconds": stats["uptime_seconds"],
            "effective_rate": stats["actual"]["effective_rate"],
            "reduction_percent": stats["reduction_percent"],
        }), 200, {'Content-Type': 'application/json'}

    @app.route('/metrics')
    def metrics():
        if prometheus_client:
            return prometheus_client.generate_latest(), 200, {'Content-Type': 'text/plain'}
        return "prometheus_client not available", 503

    return app


def _make_trace_servicer(bouncer, upstream_channel):
    """Create the gRPC TraceServicer class with the given bouncer."""

    class TraceServicer(trace_service_pb2_grpc.TraceServiceServicer):
        def Export(self, request, context):
            filtered_resource_spans = []

            for resource_spans in request.resource_spans:
                service_name = "unknown"
                for attr in resource_spans.resource.attributes:
                    if attr.key == "service.name":
                        service_name = attr.value.string_value
                        break

                filtered_scope_spans = []
                for scope_spans in resource_spans.scope_spans:
                    filtered_spans = []
                    for span in scope_spans.spans:
                        if _metrics:
                            _metrics["spans_received"].inc()

                        attrs = {}
                        for attr in span.attributes:
                            if attr.value.HasField('string_value'):
                                attrs[attr.key] = attr.value.string_value
                            elif attr.value.HasField('int_value'):
                                attrs[attr.key] = str(attr.value.int_value)
                            elif attr.value.HasField('bool_value'):
                                attrs[attr.key] = str(attr.value.bool_value)

                        duration_ms = (span.end_time_unix_nano - span.start_time_unix_nano) / 1_000_000
                        status_code = span.status.code if span.status else 0

                        span_ctx = SpanContext(
                            trace_id=span.trace_id.hex() if span.trace_id else "",
                            span_id=span.span_id.hex() if span.span_id else "",
                            parent_span_id=span.parent_span_id.hex() if span.parent_span_id else None,
                            name=span.name,
                            service=service_name,
                            duration_ms=duration_ms,
                            status_code=status_code,
                            attributes=attrs,
                            is_root=not span.parent_span_id,
                        )

                        if _metrics and "decision_latency" in _metrics:
                            with _metrics["decision_latency"].time():
                                decision, reason, rate = bouncer.decide(span_ctx)
                        else:
                            decision, reason, rate = bouncer.decide(span_ctx)

                        if decision in (Decision.PASS, Decision.SAMPLE, Decision.SUMMARIZE):
                            if _metrics:
                                _metrics["spans_passed"].labels(reason=decision.value).inc()
                            filtered_spans.append(span)
                        else:
                            if _metrics:
                                _metrics["spans_dropped"].labels(reason=reason).inc()

                    if filtered_spans:
                        new_scope_spans = trace_pb2.ScopeSpans()
                        new_scope_spans.CopyFrom(scope_spans)
                        del new_scope_spans.spans[:]
                        new_scope_spans.spans.extend(filtered_spans)
                        filtered_scope_spans.append(new_scope_spans)

                if filtered_scope_spans:
                    new_resource_spans = trace_pb2.ResourceSpans()
                    new_resource_spans.CopyFrom(resource_spans)
                    del new_resource_spans.scope_spans[:]
                    new_resource_spans.scope_spans.extend(filtered_scope_spans)
                    filtered_resource_spans.append(new_resource_spans)

            # Update prometheus gauges
            if _metrics:
                stats = bouncer.get_stats()
                _metrics["effective_rate"].set(stats['actual']['effective_rate'])
                _metrics["reduction_percent"].set(stats['reduction_percent'])

            # Forward filtered spans upstream
            upstream = trace_service_pb2_grpc.TraceServiceStub(upstream_channel)
            if filtered_resource_spans:
                filtered_request = trace_service_pb2.ExportTraceServiceRequest()
                filtered_request.resource_spans.extend(filtered_resource_spans)
                try:
                    return upstream.Export(filtered_request)
                except grpc.RpcError as e:
                    print(f"[ERROR] Upstream trace error: {e}")

            return trace_service_pb2.ExportTraceServiceResponse()

    return TraceServicer()


def _make_logs_servicer(upstream_channel):
    """Logs pass-through servicer."""

    class LogsServicer(logs_service_pb2_grpc.LogsServiceServicer):
        def Export(self, request, context):
            upstream = logs_service_pb2_grpc.LogsServiceStub(upstream_channel)
            try:
                return upstream.Export(request)
            except grpc.RpcError as e:
                print(f"[ERROR] Upstream logs error: {e}")
                return logs_service_pb2.ExportLogsServiceResponse()

    return LogsServicer()


def _make_metrics_servicer(upstream_channel):
    """Metrics pass-through servicer."""

    class MetricsServicer(metrics_service_pb2_grpc.MetricsServiceServicer):
        def Export(self, request, context):
            upstream = metrics_service_pb2_grpc.MetricsServiceStub(upstream_channel)
            try:
                return upstream.Export(request)
            except grpc.RpcError as e:
                print(f"[ERROR] Upstream metrics error: {e}")
                return metrics_service_pb2.ExportMetricsServiceResponse()

    return MetricsServicer()


def serve(config: BouncerConfig):
    """Start the bouncer server."""

    print("=" * 60)
    print("  TELEMETRY BOUNCER")
    print("  Production-Grade Telemetry Filtering")
    print("=" * 60)
    print()
    print("  Filtering: OTLP/gRPC traces (logs and metrics pass through)")
    print()

    bouncer = SmartBouncer(config)

    # Import gRPC
    try:
        _import_grpc()
    except ImportError as e:
        print(f"[ERROR] gRPC dependencies not installed: {e}")
        print("  Install with: pip install -r requirements.txt")
        sys.exit(1)

    # Init prometheus (optional)
    try:
        _init_prometheus()
    except ImportError:
        print("[WARN] prometheus_client not installed, /metrics endpoint disabled")

    upstream = os.environ.get("BOUNCER_UPSTREAM", config.server.upstream)
    print(f"[INFO] Upstream: {upstream}")

    upstream_channel = grpc.insecure_channel(upstream)

    grpc_server = grpc.server(futures.ThreadPoolExecutor(max_workers=config.server.workers))
    trace_service_pb2_grpc.add_TraceServiceServicer_to_server(
        _make_trace_servicer(bouncer, upstream_channel), grpc_server
    )
    logs_service_pb2_grpc.add_LogsServiceServicer_to_server(
        _make_logs_servicer(upstream_channel), grpc_server
    )
    metrics_service_pb2_grpc.add_MetricsServiceServicer_to_server(
        _make_metrics_servicer(upstream_channel), grpc_server
    )

    grpc_port = int(os.environ.get("BOUNCER_GRPC_PORT", config.server.grpc_port))
    grpc_server.add_insecure_port(f'[::]:{grpc_port}')
    grpc_server.start()
    print(f"[INFO] OTLP/gRPC listening on :{grpc_port}")

    # Start dashboard
    dashboard_port = int(os.environ.get("BOUNCER_DASHBOARD_PORT", config.server.dashboard_port))
    app = create_app(bouncer)

    import logging
    log = logging.getLogger('werkzeug')
    log.setLevel(logging.WARNING)

    threading.Thread(
        target=lambda: app.run(host='0.0.0.0', port=dashboard_port, threaded=True),
        daemon=True
    ).start()
    print(f"[INFO] Dashboard: http://localhost:{dashboard_port}")
    print()

    def shutdown(signum, frame):
        print("\n[INFO] Shutting down...")
        grpc_server.stop(5)
        if bouncer.llm_layer:
            bouncer.llm_layer.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    grpc_server.wait_for_termination()
