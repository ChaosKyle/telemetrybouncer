# Bouncer Lab

Test Telemetry Bouncer with real telemetry from the OpenTelemetry Demo.

## What This Does

```
OTel Demo Services --> OTel Collector --> Bouncer (:4317) --> Jaeger
                                             |
                                        Dashboard (:9090)
```

Spins up the OTel Demo (Astronomy Shop), routes all telemetry through Bouncer, which filters traces and forwards survivors to Jaeger.

## Prerequisites

- Docker and Docker Compose
- ~4GB RAM for the full demo stack

## Quick Start

```bash
cd lab
./start.sh

# Open:
#   http://localhost:8080  - OTel Demo shop (generates traffic)
#   http://localhost:9090  - Bouncer dashboard (live filtering stats)
#   http://localhost:16686 - Jaeger (what survived)
```

## Endpoints

| Service | Port | Purpose |
|---------|------|---------|
| OTel Demo Frontend | 8080 | Generate user traffic |
| Bouncer (OTLP/gRPC) | 4317 | OTLP receiver |
| Bouncer Dashboard | 9090 | Live filtering stats + stats API |
| Jaeger UI | 16686 | Trace viewer (what survived) |
| Locust | 8089 | Load generator UI |
| Prometheus | 9091 | Bouncer metrics |

## Commands

```bash
./generate_load.sh 60     # Generate 60 seconds of load
./check_savings.sh         # Check savings stats
docker compose logs -f bouncer  # Watch bouncer logs
./stop.sh                  # Stop everything
```

## What Gets Filtered

Only trace spans are filtered. Logs and metrics pass through unfiltered.

| Tier | Decision | Behavior |
|------|----------|----------|
| DROP | Health checks, probes, favicon, OPTIONS | Always dropped |
| PASS | Errors, slow requests, first occurrence | Always kept (100%) |
| SUMMARIZE | High-volume patterns (>100 identical) | 1% representative sample |
| SAMPLE | Normal traffic | Adaptive rate based on volume |

Expected reduction: **40-70%** while preserving full debugging value.

## Configuration

Lab config is in `bouncer-config.yaml`. It uses the same schema as `bouncer.yaml.example`, tuned for the OTel Demo workload.

## Protocol

OTLP/gRPC only. The Bouncer listens on port 4317 for gRPC connections.

## Clean Up

```bash
docker compose down -v
```
