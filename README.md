# Telemetry Bouncer

**Your telemetry gets bounced at the door. Only the good stuff makes it through.**

---

## The Problem

You're hemorrhaging money on observability. Every span, every trace costs you. Most of it is noise: health checks, debug logs, repetitive patterns nobody reads.

## How It Works

Telemetry Bouncer is an **OTLP/gRPC filtering proxy**. It sits between your apps (or OTel Collector) and your observability backend, and drops the noise before it hits storage.

```
[Your App] --> [OTel Collector] --> [Bouncer] --> [Only VIP Data] --> [Jaeger/etc]
                                        |
                                   [Noise = DROPPED]
```

**What gets filtered:** Trace spans only. Logs and metrics are passed through unfiltered (span filtering is where the cost savings are).

### Filtering Tiers (in order)

| Tier | Decision | What It Does |
|------|----------|-------------|
| 1 | DROP | Health checks, readiness probes, favicon, OPTIONS |
| 2 | PASS | Errors (100% kept, always) |
| 3 | PASS | Slow requests >1s (100% kept) |
| 4 | PASS | Related spans in important traces (context preserved) |
| 5 | PASS | First occurrence of any pattern |
| 6 | SUMMARIZE | High-volume patterns reduced to ~1% representative sample |
| 7 | SAMPLE | LLM-informed rate (if LLM enabled, async, never blocks) |
| 8 | SAMPLE | Adaptive sampling based on volume/error rate |

### Guarantees

- 100% of errors kept
- 100% of slow requests kept
- First occurrence of every pattern kept
- Trace context preserved (parent important = children kept)
- Never below 1% sampling for any pattern

## Quick Start

```bash
# Clone
git clone https://github.com/ChaosKyle/telemetrybouncer.git
cd telemetrybouncer

# Install
pip install -r requirements.txt

# Configure
cp bouncer.yaml.example bouncer.yaml
# Edit bouncer.yaml: set server.upstream to your backend

# Run
python -m telemetrybouncer
```

This starts:
- **OTLP/gRPC** listener on `:4317` (point your OTel Collector here)
- **Dashboard** on `:9090` (stats, live filtering view)

See [docs/quickstart.md](docs/quickstart.md) for the full guide.

## Configuration

One config file: `bouncer.yaml`. All keys are validated on startup. Unknown keys cause a startup error (no silent config drift).

```yaml
server:
  grpc_port: 4317
  dashboard_port: 9090
  upstream: "your-backend:4317"

sampling:
  base_sample_rate: 0.10
  error_sample_rate: 1.0       # Never drop errors
  slow_threshold_ms: 1000      # Keep slow requests
  always_keep_first: true
  preserve_trace_context: true

  always_drop_patterns:        # Regex, case-insensitive
    - "^health"
    - "kube-probe"
    - "favicon\\.ico"

  always_pass_patterns:
    - "error"
    - "fatal"
    - "timeout"

llm:
  enabled: false               # Optional, async, never blocks
  endpoint: ""                 # e.g. Ollama: http://localhost:11434/api/generate

sanitize:
  enabled: true                # Strip PII before LLM sees data
```

See [bouncer.yaml.example](bouncer.yaml.example) for all options.

## Lab: See It In Action

Test Bouncer with real telemetry from the OpenTelemetry Demo:

```bash
cd lab
./start.sh

# Open:
#   http://localhost:8080  - OTel Demo shop (generates traffic)
#   http://localhost:9090  - Bouncer dashboard (watch filtering)
#   http://localhost:16686 - Jaeger (what survived)
```

See [lab/README.md](lab/README.md) for full lab documentation.

## Supported Protocols

| Protocol | Status | Notes |
|----------|--------|-------|
| OTLP/gRPC traces | Supported | Full filtering with SmartBouncer |
| OTLP/gRPC logs | Pass-through | Forwarded unfiltered |
| OTLP/gRPC metrics | Pass-through | Forwarded unfiltered |
| OTLP/HTTP | Not implemented | Use gRPC |

## Project Structure

```
telemetrybouncer/          # Canonical Python package
  __init__.py
  config.py                # Typed, validated config
  engine.py                # SmartBouncer decision engine
  server.py                # OTLP proxy + dashboard server
  llm.py                   # Optional async LLM layer
  sanitize.py              # PII sanitizer
  __main__.py              # CLI entrypoint
tests/                     # Unit and integration tests
lab/                       # Docker-based test lab with OTel Demo
examples/                  # Demo/experimental code (Go agent, simple bouncer)
```

## LLM Layer (Optional)

The LLM layer is **optional and async**. It never blocks the hot path:
1. Cache lookup (microseconds)
2. Cache miss -> return default, queue pattern for LLM
3. Background batch LLM inference
4. Future spans get LLM-informed decision from cache

Works with Ollama, OpenAI-compatible APIs, or any HTTP endpoint. Set `llm.endpoint` in config. Leave empty for pure rule-based filtering (recommended to start).

## DevSecOps Agent

Pre-commit hook that critiques every commit for security vulnerabilities, tracking violations, and philosophy violations:

```bash
./agents/python/setup_devsecops.sh
```

See [docs/devsecops.md](docs/devsecops.md) for documentation.

## Philosophy

**You own the data. Not Datadog. Not New Relic. Not Grafana Cloud. Not us. YOU.**

- Local-first, self-hostable
- No tracking, no phone-home, no analytics
- MIT licensed
- No vendor lock-in

---

**Built fast. Built mean.**
