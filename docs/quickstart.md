# Quick Start

Get Telemetry Bouncer running in 2 minutes.

## Prerequisites

- Python 3.10+
- An OTLP/gRPC telemetry source (your app, OTel Collector, etc.)
- An OTLP/gRPC backend (Jaeger, Tempo, etc.)

## Install

```bash
git clone https://github.com/ChaosKyle/telemetrybouncer.git
cd telemetrybouncer
pip install -r requirements.txt
```

## Configure

```bash
cp bouncer.yaml.example bouncer.yaml
```

Edit `bouncer.yaml`:

```yaml
server:
  upstream: "your-backend:4317"   # Where to forward filtered traces
```

All config keys are validated on startup. Unknown keys cause an error.

## Run

```bash
python -m telemetrybouncer
```

Or with a custom config path:

```bash
python -m telemetrybouncer -c /path/to/bouncer.yaml
```

Or via environment variable:

```bash
BOUNCER_CONFIG=/path/to/bouncer.yaml python -m telemetrybouncer
```

## What's Running

After startup you have:

| Endpoint | Port | Purpose |
|----------|------|---------|
| OTLP/gRPC | 4317 | Point your OTel Collector or app here |
| Dashboard | 9090 | Live stats UI at http://localhost:9090 |
| Stats API | 9090 | JSON stats at http://localhost:9090/api/stats |
| Health | 9090 | Health check at http://localhost:9090/health |
| Metrics | 9090 | Prometheus metrics at http://localhost:9090/metrics |

## Point Your Collector at Bouncer

In your OTel Collector config, change the exporter to point at Bouncer:

```yaml
exporters:
  otlp/bouncer:
    endpoint: bouncer-host:4317
    tls:
      insecure: true
```

Bouncer filters traces and forwards survivors to the upstream backend you configured.

## Test with the Lab

For a full end-to-end test with real OpenTelemetry Demo traffic:

```bash
cd lab
./start.sh
```

This starts Bouncer + OTel Demo + Jaeger + Prometheus in Docker. See [../lab/README.md](../lab/README.md).

## Verify

```bash
# Check health
curl http://localhost:9090/health

# Check stats
curl http://localhost:9090/api/stats
```

Open http://localhost:9090 to see the live dashboard.

## What Gets Filtered

Only **trace spans** are filtered. Logs and metrics pass through unfiltered.

Filtering tiers (in priority order):
1. **DROP** - Health checks, probes, favicon, OPTIONS
2. **PASS** - Errors (100% kept)
3. **PASS** - Slow requests >1s
4. **PASS** - Related spans in important traces
5. **PASS** - First occurrence of any pattern
6. **SUMMARIZE** - High-volume patterns (~1% representative sample)
7. **SAMPLE** - LLM-informed (if enabled)
8. **SAMPLE** - Adaptive rate based on volume

## Next Steps

1. Tune `sampling` config for your workload
2. Watch the dashboard to understand your traffic patterns
3. Optionally enable the LLM layer for smarter decisions
4. Set up the DevSecOps pre-commit hook

---

**You own the data. Not Datadog. Not New Relic. Not Grafana Cloud. Not us. YOU.**
