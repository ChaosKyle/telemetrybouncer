# Telemetry Bouncer Lab

**Test Smart Bouncer with real telemetry from OpenTelemetry Demo.**

Production-grade filtering. Not blind dropping.

## What This Lab Does

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   OTel Demo     │────▶│    BOUNCER      │────▶│  Jaeger/stdout  │
│  (microservices)│     │  (the gatekeeper)│     │  (what survives)│
└─────────────────┘     └─────────────────┘     └─────────────────┘
         │                      │
         │                      ▼
         │              ┌─────────────────┐
         │              │   Dashboard     │
         │              │  (savings %)    │
         │              └─────────────────┘
         │
         ▼
   100% telemetry              Only VIP data
   (the bullshit)              (the good shit)
```

## Quick Start

```bash
# Start the lab
cd lab
docker compose up -d

# Watch the chaos
open http://localhost:8080    # OTel Demo frontend
open http://localhost:9090    # Bouncer dashboard
open http://localhost:16686   # Jaeger UI (what survived)

# Generate load
./generate_load.sh

# See the savings
./check_savings.sh
```

## What's Running

| Service | Port | Purpose |
|---------|------|---------|
| OTel Demo Frontend | 8080 | Generate user traffic |
| Bouncer Agent | 4317 | OTLP receiver (gatekeeper) |
| Bouncer Dashboard | 9090 | Real-time savings stats |
| Jaeger | 16686 | See what telemetry survived |
| Prometheus | 9091 | Bouncer metrics |

## The Experiment

1. **Baseline**: Run OTel Demo → Direct to Jaeger. Count traces/spans.
2. **With Bouncer**: Run OTel Demo → Bouncer → Jaeger. Count what survives.
3. **Calculate savings**: `(baseline - survived) / baseline * 100`

Expected result: **40-70% reduction** while keeping 100% debugging value.

The goal isn't maximum reduction - it's maximum value per dollar.

## Configuration

Edit `bouncer-config.yaml` to tune:
- `aggressive`: 1-10 (default 8, higher = more bouncing)
- `always_bounce`: Patterns to always drop
- `always_allow`: VIP patterns that always pass

## Smart Bouncer Guarantees

**These are NEVER violated:**

| Guarantee | What It Means |
|-----------|---------------|
| 100% errors kept | Every error, exception, panic passes through |
| 100% slow requests | Requests >1s always kept (configurable) |
| First occurrence kept | New patterns always captured |
| Trace context preserved | If parent is important, children kept |
| Never below 1% | Even noisiest patterns get representation |

## What Gets Dropped (Only True Garbage)

- Health probes (`/health`, `/ready`, `kube-probe`)
- Favicon requests
- OPTIONS preflight
- gRPC health checks

## What Gets Sampled (Adaptive)

- High-volume successful requests (10% base, adaptive)
- Repetitive patterns (1% after 100 occurrences)
- Normal traffic (boosted 2x for root spans)

## Clean Up

```bash
docker compose down -v
```

---

**You own the data. This lab proves it.**
