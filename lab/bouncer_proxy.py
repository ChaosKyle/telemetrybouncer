#!/usr/bin/env python3
"""
Telemetry Bouncer - OTLP Proxy (Smart Mode)

Production-grade telemetry filtering. Not blind dropping.

Guarantees:
- 100% of errors kept
- 100% of slow requests kept
- First occurrence of any pattern kept
- Trace context preserved (parent important = children kept)
- Adaptive sampling for high-volume patterns
- Never below 1% for any pattern
"""

import os
import signal
import sys
import threading
import time
from concurrent import futures

import grpc
import yaml
from flask import Flask, jsonify, render_template_string
from prometheus_client import Counter, Gauge, Histogram, generate_latest

# Add parent directory for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'agents', 'python'))

try:
    from smart_bouncer import SmartBouncer, SmartBouncerConfig, SpanContext, Decision, load_config
    SMART_BOUNCER_AVAILABLE = True
except ImportError as e:
    print(f"[WARN] SmartBouncer not available: {e}")
    SMART_BOUNCER_AVAILABLE = False

# ============================================
# OTLP Proto imports
# ============================================
try:
    from opentelemetry.proto.collector.trace.v1 import (
        trace_service_pb2,
        trace_service_pb2_grpc,
    )
    from opentelemetry.proto.collector.logs.v1 import (
        logs_service_pb2,
        logs_service_pb2_grpc,
    )
    from opentelemetry.proto.collector.metrics.v1 import (
        metrics_service_pb2,
        metrics_service_pb2_grpc,
    )
    from opentelemetry.proto.trace.v1 import trace_pb2
    from opentelemetry.proto.logs.v1 import logs_pb2
    OTLP_AVAILABLE = True
except ImportError:
    print("[WARN] OTLP proto modules not available.")
    OTLP_AVAILABLE = False


# ============================================
# Prometheus Metrics
# ============================================
SPANS_RECEIVED = Counter('bouncer_spans_received_total', 'Total spans received')
SPANS_PASSED = Counter('bouncer_spans_passed_total', 'Spans passed through', ['reason'])
SPANS_DROPPED = Counter('bouncer_spans_dropped_total', 'Spans dropped', ['reason'])
LOGS_RECEIVED = Counter('bouncer_logs_received_total', 'Total logs received')
LOGS_PASSED = Counter('bouncer_logs_passed_total', 'Logs passed through')
LOGS_DROPPED = Counter('bouncer_logs_dropped_total', 'Logs dropped')
EFFECTIVE_RATE = Gauge('bouncer_effective_sample_rate', 'Effective sample rate')
REDUCTION_PERCENT = Gauge('bouncer_reduction_percent', 'Percentage of telemetry reduced')
DECISION_LATENCY = Histogram('bouncer_decision_latency_seconds', 'Decision latency',
                              buckets=[.0001, .0005, .001, .005, .01, .05, .1])

# Global bouncer instance
smart_bouncer = None


# ============================================
# OTLP gRPC Services
# ============================================
if OTLP_AVAILABLE:
    class TraceServicer(trace_service_pb2_grpc.TraceServiceServicer):
        """OTLP Trace receiver with smart filtering."""

        def __init__(self, upstream_channel):
            self.upstream = trace_service_pb2_grpc.TraceServiceStub(upstream_channel)

        def Export(self, request, context):
            filtered_resource_spans = []

            for resource_spans in request.resource_spans:
                # Extract service name from resource
                service_name = "unknown"
                for attr in resource_spans.resource.attributes:
                    if attr.key == "service.name":
                        service_name = attr.value.string_value
                        break

                filtered_scope_spans = []

                for scope_spans in resource_spans.scope_spans:
                    filtered_spans = []

                    for span in scope_spans.spans:
                        SPANS_RECEIVED.inc()

                        # Build SpanContext for smart decision
                        attrs = {}
                        for attr in span.attributes:
                            if attr.value.HasField('string_value'):
                                attrs[attr.key] = attr.value.string_value
                            elif attr.value.HasField('int_value'):
                                attrs[attr.key] = str(attr.value.int_value)
                            elif attr.value.HasField('bool_value'):
                                attrs[attr.key] = str(attr.value.bool_value)

                        # Calculate duration in ms
                        duration_ms = (span.end_time_unix_nano - span.start_time_unix_nano) / 1_000_000

                        # Get status code
                        status_code = span.status.code if span.status else 0

                        # Build context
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

                        # Make decision
                        with DECISION_LATENCY.time():
                            decision, reason, rate = smart_bouncer.decide(span_ctx)

                        if decision in (Decision.PASS, Decision.SAMPLE, Decision.SUMMARIZE):
                            SPANS_PASSED.labels(reason=decision.value).inc()
                            filtered_spans.append(span)
                        else:
                            SPANS_DROPPED.labels(reason=reason).inc()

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

            # Update metrics
            stats = smart_bouncer.get_stats()
            EFFECTIVE_RATE.set(stats['actual']['effective_rate'])
            REDUCTION_PERCENT.set(stats['reduction_percent'])

            # Forward filtered spans
            if filtered_resource_spans:
                filtered_request = trace_service_pb2.ExportTraceServiceRequest()
                filtered_request.resource_spans.extend(filtered_resource_spans)
                try:
                    return self.upstream.Export(filtered_request)
                except grpc.RpcError as e:
                    print(f"[ERROR] Upstream error: {e}")

            return trace_service_pb2.ExportTraceServiceResponse()


    class LogsServicer(logs_service_pb2_grpc.LogsServiceServicer):
        """OTLP Logs receiver - errors always pass."""

        def __init__(self, upstream_channel):
            self.upstream = logs_service_pb2_grpc.LogsServiceStub(upstream_channel)

        def Export(self, request, context):
            # For now, pass all logs through
            # Logs are harder to sample safely - errors are often in logs
            try:
                return self.upstream.Export(request)
            except grpc.RpcError as e:
                print(f"[ERROR] Upstream error: {e}")
                return logs_service_pb2.ExportLogsServiceResponse()


    class MetricsServicer(metrics_service_pb2_grpc.MetricsServiceServicer):
        """OTLP Metrics receiver - pass through."""

        def __init__(self, upstream_channel):
            self.upstream = metrics_service_pb2_grpc.MetricsServiceStub(upstream_channel)

        def Export(self, request, context):
            try:
                return self.upstream.Export(request)
            except grpc.RpcError as e:
                print(f"[ERROR] Upstream error: {e}")
                return metrics_service_pb2.ExportMetricsServiceResponse()


# ============================================
# Dashboard
# ============================================
app = Flask(__name__)

DASHBOARD_HTML = """
<!DOCTYPE html>
<html>
<head>
    <title>Smart Bouncer</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { background: #0a0a0a; color: #e0e0e0; font-family: 'SF Mono', monospace; padding: 20px; }
        h1 { text-align: center; margin-bottom: 5px; color: #4ade80; }
        .subtitle { text-align: center; color: #666; margin-bottom: 30px; font-size: 0.9rem; }
        .grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 15px; margin-bottom: 30px; }
        .card { background: #1a1a1a; border: 1px solid #333; border-radius: 8px; padding: 20px; }
        .card.highlight { border-color: #4ade80; }
        .card.warn { border-color: #f59e0b; }
        .label { color: #888; font-size: 0.75rem; text-transform: uppercase; letter-spacing: 1px; }
        .value { font-size: 2rem; font-weight: 600; margin-top: 5px; }
        .value.green { color: #4ade80; }
        .value.yellow { color: #fbbf24; }
        .value.red { color: #f87171; }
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
        .guarantees li:before { content: "✓ "; color: #4ade80; }
    </style>
</head>
<body>
    <h1>SMART BOUNCER</h1>
    <p class="subtitle">Production-Grade Telemetry Filtering</p>

    <div class="guarantees">
        <h3>Guarantees (Never Violated)</h3>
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
        <div class="card highlight"><div class="label">Effective Rate</div><div class="value green" id="rate">100%</div></div>
    </div>

    <div class="grid">
        <div class="card"><div class="label">PASS (Always)</div><div class="value" id="pass">0</div></div>
        <div class="card"><div class="label">SAMPLE (Adaptive)</div><div class="value" id="sample">0</div></div>
        <div class="card"><div class="label">SUMMARIZE</div><div class="value" id="summarize">0</div></div>
        <div class="card"><div class="label">DROP (Garbage)</div><div class="value" id="drop">0</div></div>
    </div>

    <div class="section">
        <h2>> TOP PATTERNS</h2>
        <table>
            <thead>
                <tr><th>Pattern</th><th>Count</th><th>Kept</th><th>Rate</th><th>Errors</th></tr>
            </thead>
            <tbody id="patterns"></tbody>
        </table>
    </div>

    <script>
        async function update() {
            try {
                const resp = await fetch('/stats');
                const data = await resp.json();

                document.getElementById('total').textContent = data.total_processed.toLocaleString();
                document.getElementById('kept').textContent = data.actual.kept.toLocaleString();
                document.getElementById('reduced').textContent = data.actual.dropped.toLocaleString();
                document.getElementById('rate').textContent = (data.actual.effective_rate * 100).toFixed(1) + '%';

                document.getElementById('pass').textContent = data.decisions.PASS || 0;
                document.getElementById('sample').textContent = data.decisions.SAMPLE || 0;
                document.getElementById('summarize').textContent = data.decisions.SUMMARIZE || 0;
                document.getElementById('drop').textContent = data.decisions.DROP || 0;

                const tbody = document.getElementById('patterns');
                tbody.innerHTML = data.top_patterns.map(p => `
                    <tr>
                        <td>${p.pattern}</td>
                        <td>${p.count.toLocaleString()}</td>
                        <td>${p.kept.toLocaleString()}</td>
                        <td><span class="badge ${p.sample_rate === '100.0%' ? 'pass' : 'sample'}">${p.sample_rate}</span></td>
                        <td>${p.error_rate}</td>
                    </tr>
                `).join('');
            } catch (e) {
                console.error('Failed to fetch stats:', e);
            }
        }
        setInterval(update, 1000);
        update();
    </script>
</body>
</html>
"""

@app.route('/')
def dashboard():
    return render_template_string(DASHBOARD_HTML)

@app.route('/stats')
def get_stats():
    if smart_bouncer:
        return jsonify(smart_bouncer.get_stats())
    return jsonify({"error": "Bouncer not initialized"})

@app.route('/health')
def health():
    if smart_bouncer:
        stats = smart_bouncer.get_stats()
        return jsonify({
            "status": "healthy",
            "mode": "smart",
            "effective_rate": stats['actual']['effective_rate'],
            "reduction_percent": stats['reduction_percent'],
        })
    return jsonify({"status": "initializing"})

@app.route('/metrics')
def metrics():
    return generate_latest()


# ============================================
# Main
# ============================================
def serve():
    global smart_bouncer

    print("=" * 60)
    print("  SMART BOUNCER - Production-Grade Filtering")
    print("=" * 60)
    print()
    print("  Guarantees:")
    print("    ✓ 100% of errors kept")
    print("    ✓ 100% of slow requests kept")
    print("    ✓ First occurrence always kept")
    print("    ✓ Trace context preserved")
    print("    ✓ Never below 1% sampling")
    print()

    # Load config
    config_path = os.environ.get("BOUNCER_CONFIG", "bouncer.yaml")

    if SMART_BOUNCER_AVAILABLE:
        config = load_config(config_path)
        smart_bouncer = SmartBouncer(config)
        print(f"[INFO] SmartBouncer loaded from {config_path}")
    else:
        print("[ERROR] SmartBouncer not available!")
        sys.exit(1)

    # Get upstream
    upstream = os.environ.get("BOUNCER_UPSTREAM", "jaeger:4317")
    print(f"[INFO] Upstream: {upstream}")

    # Start gRPC server
    if OTLP_AVAILABLE:
        upstream_channel = grpc.insecure_channel(upstream)

        grpc_server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
        trace_service_pb2_grpc.add_TraceServiceServicer_to_server(
            TraceServicer(upstream_channel), grpc_server
        )
        logs_service_pb2_grpc.add_LogsServiceServicer_to_server(
            LogsServicer(upstream_channel), grpc_server
        )
        metrics_service_pb2_grpc.add_MetricsServiceServicer_to_server(
            MetricsServicer(upstream_channel), grpc_server
        )

        grpc_server.add_insecure_port('[::]:4317')
        grpc_server.start()
        print("[INFO] OTLP gRPC listening on :4317")

    # Start dashboard
    dashboard_port = int(os.environ.get("BOUNCER_DASHBOARD_PORT", "9090"))
    print(f"[INFO] Dashboard: http://localhost:{dashboard_port}")
    print()

    threading.Thread(
        target=lambda: app.run(host='0.0.0.0', port=dashboard_port, threaded=True),
        daemon=True
    ).start()

    # Shutdown handler
    def shutdown(signum, frame):
        print("\n[INFO] Shutting down...")
        if OTLP_AVAILABLE:
            grpc_server.stop(5)
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    if OTLP_AVAILABLE:
        grpc_server.wait_for_termination()
    else:
        while True:
            time.sleep(1)


if __name__ == "__main__":
    serve()
