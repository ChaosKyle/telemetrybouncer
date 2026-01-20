#!/usr/bin/env python3
"""
Telemetry Bouncer - OTLP Proxy
Receives OTLP telemetry, bounces the noise, forwards the good shit.

Your telemetry gets bounced at the door. Only the VIPs make it through.
"""

import json
import os
import re
import signal
import sys
import threading
import time
from collections import defaultdict
from concurrent import futures
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import grpc
import yaml
from flask import Flask, jsonify, render_template_string
from prometheus_client import Counter, Gauge, Histogram, generate_latest

# Add parent directory for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sanitize import sanitize

# ============================================
# OTLP Proto imports (generated)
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
    print("[WARN] OTLP proto modules not available. Install opentelemetry-proto.")
    OTLP_AVAILABLE = False


# ============================================
# Prometheus Metrics
# ============================================
SPANS_RECEIVED = Counter('bouncer_spans_received_total', 'Total spans received')
SPANS_BOUNCED = Counter('bouncer_spans_bounced_total', 'Total spans bounced')
SPANS_ALLOWED = Counter('bouncer_spans_allowed_total', 'Total spans allowed')
LOGS_RECEIVED = Counter('bouncer_logs_received_total', 'Total logs received')
LOGS_BOUNCED = Counter('bouncer_logs_bounced_total', 'Total logs bounced')
LOGS_ALLOWED = Counter('bouncer_logs_allowed_total', 'Total logs allowed')
SAVINGS_PERCENT = Gauge('bouncer_savings_percent', 'Percentage of telemetry bounced')
DECISION_LATENCY = Histogram('bouncer_decision_latency_seconds', 'Bounce decision latency')


# ============================================
# Bouncer Stats
# ============================================
@dataclass
class BouncerStats:
    spans_received: int = 0
    spans_bounced: int = 0
    spans_allowed: int = 0
    logs_received: int = 0
    logs_bounced: int = 0
    logs_allowed: int = 0
    metrics_received: int = 0
    metrics_bounced: int = 0
    metrics_allowed: int = 0
    start_time: float = field(default_factory=time.time)
    pattern_hits: Dict[str, int] = field(default_factory=lambda: defaultdict(int))

    @property
    def total_received(self) -> int:
        return self.spans_received + self.logs_received + self.metrics_received

    @property
    def total_bounced(self) -> int:
        return self.spans_bounced + self.logs_bounced + self.metrics_bounced

    @property
    def savings_percent(self) -> float:
        if self.total_received == 0:
            return 0.0
        return (self.total_bounced / self.total_received) * 100

    def to_dict(self) -> dict:
        return {
            "spans": {
                "received": self.spans_received,
                "bounced": self.spans_bounced,
                "allowed": self.spans_allowed,
            },
            "logs": {
                "received": self.logs_received,
                "bounced": self.logs_bounced,
                "allowed": self.logs_allowed,
            },
            "metrics": {
                "received": self.metrics_received,
                "bounced": self.metrics_bounced,
                "allowed": self.metrics_allowed,
            },
            "totals": {
                "received": self.total_received,
                "bounced": self.total_bounced,
                "allowed": self.total_received - self.total_bounced,
            },
            "savings_percent": round(self.savings_percent, 2),
            "uptime_seconds": int(time.time() - self.start_time),
            "top_bounced_patterns": dict(
                sorted(self.pattern_hits.items(), key=lambda x: x[1], reverse=True)[:10]
            ),
        }


# Global stats
stats = BouncerStats()
stats_lock = threading.Lock()


# ============================================
# Bouncer Core
# ============================================
class BouncerCore:
    """Core bounce decision logic."""

    def __init__(self, config_path: str = "bouncer.yaml"):
        self.config = self._load_config(config_path)
        self._compile_patterns()

    def _load_config(self, config_path: str) -> dict:
        if os.path.exists(config_path):
            with open(config_path) as f:
                return yaml.safe_load(f)
        return self._default_config()

    def _default_config(self) -> dict:
        return {
            "rules": {
                "aggressive": 8,
                "always_bounce": ["health", "favicon", "OPTIONS"],
                "always_allow": ["ERROR", "FATAL", "panic"],
            }
        }

    def _compile_patterns(self):
        """Pre-compile regex patterns for speed."""
        rules = self.config.get("rules", {})

        self.bounce_patterns = [
            re.compile(p, re.IGNORECASE)
            for p in rules.get("always_bounce", [])
        ]
        self.allow_patterns = [
            re.compile(p, re.IGNORECASE)
            for p in rules.get("always_allow", [])
        ]

    def should_bounce_span(self, span_name: str, attributes: dict) -> tuple[bool, str]:
        """Decide if a span should be bounced."""
        # Build searchable text from span
        text = span_name
        for key, value in attributes.items():
            text += f" {key}={value}"

        return self._decide(text)

    def should_bounce_log(self, body: str, severity: str, attributes: dict) -> tuple[bool, str]:
        """Decide if a log should be bounced."""
        text = f"{severity} {body}"
        for key, value in attributes.items():
            text += f" {key}={value}"

        return self._decide(text)

    def _decide(self, text: str) -> tuple[bool, str]:
        """Core decision logic. Returns (should_bounce, reason)."""
        # Check VIP list first (always allow)
        for pattern in self.allow_patterns:
            if pattern.search(text):
                return False, f"VIP: {pattern.pattern}"

        # Check noise gate (always bounce)
        for pattern in self.bounce_patterns:
            if pattern.search(text):
                return True, f"NOISE: {pattern.pattern}"

        # Default based on aggressiveness
        aggressive = self.config.get("rules", {}).get("aggressive", 5)
        if aggressive > 7:
            # High aggression: bounce by default
            return True, "DEFAULT_BOUNCE"
        return False, "DEFAULT_ALLOW"


# Global bouncer
bouncer = None


# ============================================
# OTLP gRPC Services
# ============================================
if OTLP_AVAILABLE:
    class TraceServicer(trace_service_pb2_grpc.TraceServiceServicer):
        """OTLP Trace receiver - bounces noisy spans."""

        def __init__(self, upstream_channel):
            self.upstream = trace_service_pb2_grpc.TraceServiceStub(upstream_channel)

        def Export(self, request, context):
            global stats

            filtered_resource_spans = []

            for resource_spans in request.resource_spans:
                filtered_scope_spans = []

                for scope_spans in resource_spans.scope_spans:
                    filtered_spans = []

                    for span in scope_spans.spans:
                        with stats_lock:
                            stats.spans_received += 1
                        SPANS_RECEIVED.inc()

                        # Extract attributes
                        attrs = {}
                        for attr in span.attributes:
                            attrs[attr.key] = str(attr.value)

                        # Make bounce decision
                        with DECISION_LATENCY.time():
                            should_bounce, reason = bouncer.should_bounce_span(
                                span.name, attrs
                            )

                        if should_bounce:
                            with stats_lock:
                                stats.spans_bounced += 1
                                stats.pattern_hits[reason] += 1
                            SPANS_BOUNCED.inc()
                        else:
                            with stats_lock:
                                stats.spans_allowed += 1
                            SPANS_ALLOWED.inc()
                            filtered_spans.append(span)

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

            # Update savings metric
            SAVINGS_PERCENT.set(stats.savings_percent)

            # Forward filtered spans to upstream
            if filtered_resource_spans:
                filtered_request = trace_service_pb2.ExportTraceServiceRequest()
                filtered_request.resource_spans.extend(filtered_resource_spans)
                try:
                    return self.upstream.Export(filtered_request)
                except grpc.RpcError as e:
                    print(f"[ERROR] Upstream error: {e}")

            return trace_service_pb2.ExportTraceServiceResponse()


    class LogsServicer(logs_service_pb2_grpc.LogsServiceServicer):
        """OTLP Logs receiver - bounces noisy logs."""

        def __init__(self, upstream_channel):
            self.upstream = logs_service_pb2_grpc.LogsServiceStub(upstream_channel)

        def Export(self, request, context):
            global stats

            filtered_resource_logs = []

            for resource_logs in request.resource_logs:
                filtered_scope_logs = []

                for scope_logs in resource_logs.scope_logs:
                    filtered_logs = []

                    for log_record in scope_logs.log_records:
                        with stats_lock:
                            stats.logs_received += 1
                        LOGS_RECEIVED.inc()

                        # Extract body and attributes
                        body = str(log_record.body)
                        severity = str(log_record.severity_text)
                        attrs = {}
                        for attr in log_record.attributes:
                            attrs[attr.key] = str(attr.value)

                        # Make bounce decision
                        with DECISION_LATENCY.time():
                            should_bounce, reason = bouncer.should_bounce_log(
                                body, severity, attrs
                            )

                        if should_bounce:
                            with stats_lock:
                                stats.logs_bounced += 1
                                stats.pattern_hits[reason] += 1
                            LOGS_BOUNCED.inc()
                        else:
                            with stats_lock:
                                stats.logs_allowed += 1
                            LOGS_ALLOWED.inc()
                            filtered_logs.append(log_record)

                    if filtered_logs:
                        new_scope_logs = logs_pb2.ScopeLogs()
                        new_scope_logs.CopyFrom(scope_logs)
                        del new_scope_logs.log_records[:]
                        new_scope_logs.log_records.extend(filtered_logs)
                        filtered_scope_logs.append(new_scope_logs)

                if filtered_scope_logs:
                    new_resource_logs = logs_pb2.ResourceLogs()
                    new_resource_logs.CopyFrom(resource_logs)
                    del new_resource_logs.scope_logs[:]
                    new_resource_logs.scope_logs.extend(filtered_scope_logs)
                    filtered_resource_logs.append(new_resource_logs)

            # Update savings metric
            SAVINGS_PERCENT.set(stats.savings_percent)

            # Forward filtered logs to upstream
            if filtered_resource_logs:
                filtered_request = logs_service_pb2.ExportLogsServiceRequest()
                filtered_request.resource_logs.extend(filtered_resource_logs)
                try:
                    return self.upstream.Export(filtered_request)
                except grpc.RpcError as e:
                    print(f"[ERROR] Upstream error: {e}")

            return logs_service_pb2.ExportLogsServiceResponse()


    class MetricsServicer(metrics_service_pb2_grpc.MetricsServiceServicer):
        """OTLP Metrics receiver - passes through (for now)."""

        def __init__(self, upstream_channel):
            self.upstream = metrics_service_pb2_grpc.MetricsServiceStub(upstream_channel)

        def Export(self, request, context):
            # For now, pass metrics through
            # Future: filter noisy metrics
            try:
                return self.upstream.Export(request)
            except grpc.RpcError as e:
                print(f"[ERROR] Upstream error: {e}")
                return metrics_service_pb2.ExportMetricsServiceResponse()


# ============================================
# Dashboard / HTTP Server
# ============================================
app = Flask(__name__)

DASHBOARD_HTML = """
<!DOCTYPE html>
<html>
<head>
    <title>Bouncer Lab</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { background: #000; color: #0f0; font-family: monospace; padding: 20px; }
        h1 { text-align: center; margin-bottom: 20px; text-shadow: 0 0 10px #0f0; }
        .stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 15px; margin-bottom: 30px; }
        .stat { border: 1px solid #333; padding: 20px; text-align: center; }
        .stat.highlight { border-color: #0f0; box-shadow: 0 0 10px rgba(0,255,0,0.3); }
        .label { color: #666; font-size: 0.8rem; }
        .value { font-size: 2rem; font-weight: bold; }
        .bounced { color: #f00; }
        .allowed { color: #0f0; }
        .savings { color: #ff0; text-shadow: 0 0 5px #ff0; }
        .patterns { margin-top: 20px; }
        .patterns h2 { margin-bottom: 10px; color: #0a0; }
        .pattern { padding: 5px 10px; border-bottom: 1px solid #222; }
        .pattern-count { float: right; color: #f00; }
    </style>
</head>
<body>
    <h1>TELEMETRY BOUNCER LAB</h1>
    <div class="stats">
        <div class="stat"><div class="label">SPANS RECEIVED</div><div class="value" id="spans-recv">0</div></div>
        <div class="stat"><div class="label">SPANS BOUNCED</div><div class="value bounced" id="spans-bounce">0</div></div>
        <div class="stat"><div class="label">LOGS RECEIVED</div><div class="value" id="logs-recv">0</div></div>
        <div class="stat"><div class="label">LOGS BOUNCED</div><div class="value bounced" id="logs-bounce">0</div></div>
    </div>
    <div class="stats">
        <div class="stat highlight"><div class="label">TOTAL RECEIVED</div><div class="value" id="total-recv">0</div></div>
        <div class="stat highlight"><div class="label">TOTAL BOUNCED</div><div class="value bounced" id="total-bounce">0</div></div>
        <div class="stat highlight"><div class="label">TOTAL ALLOWED</div><div class="value allowed" id="total-allow">0</div></div>
        <div class="stat highlight"><div class="label">SAVINGS</div><div class="value savings" id="savings">0%</div></div>
    </div>
    <div class="patterns">
        <h2>> TOP BOUNCED PATTERNS</h2>
        <div id="pattern-list"></div>
    </div>
    <script>
        async function update() {
            const resp = await fetch('/stats');
            const data = await resp.json();
            document.getElementById('spans-recv').textContent = data.spans.received;
            document.getElementById('spans-bounce').textContent = data.spans.bounced;
            document.getElementById('logs-recv').textContent = data.logs.received;
            document.getElementById('logs-bounce').textContent = data.logs.bounced;
            document.getElementById('total-recv').textContent = data.totals.received;
            document.getElementById('total-bounce').textContent = data.totals.bounced;
            document.getElementById('total-allow').textContent = data.totals.allowed;
            document.getElementById('savings').textContent = data.savings_percent + '%';

            const patterns = Object.entries(data.top_bounced_patterns);
            const list = document.getElementById('pattern-list');
            list.innerHTML = patterns.map(([p, c]) =>
                `<div class="pattern">${p}<span class="pattern-count">${c}</span></div>`
            ).join('');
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
    return jsonify(stats.to_dict())

@app.route('/health')
def health():
    return jsonify({"status": "bouncing", "savings": stats.savings_percent})

@app.route('/metrics')
def metrics():
    return generate_latest()


# ============================================
# Main
# ============================================
def serve():
    global bouncer

    print("=" * 60)
    print("  TELEMETRY BOUNCER - OTLP PROXY")
    print("  Your telemetry gets bounced at the door.")
    print("=" * 60)
    print()

    # Load config
    config_path = os.environ.get("BOUNCER_CONFIG", "bouncer.yaml")
    bouncer = BouncerCore(config_path)
    print(f"[INFO] Loaded config from {config_path}")

    # Get upstream endpoint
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
    else:
        print("[WARN] OTLP not available - running dashboard only")

    # Start HTTP server for dashboard
    dashboard_port = int(os.environ.get("BOUNCER_DASHBOARD_PORT", "9090"))
    print(f"[INFO] Dashboard listening on :{dashboard_port}")
    print()
    print("Built fast. Built mean. Only the good shit gets through.")
    print()

    # Run Flask in a thread
    threading.Thread(
        target=lambda: app.run(host='0.0.0.0', port=dashboard_port, threaded=True),
        daemon=True
    ).start()

    # Wait for shutdown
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
