# Telemetry Bouncer Lab

**Test the Bouncer with real telemetry from OpenTelemetry Demo.**

Watch your observability bill get shredded in real-time.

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

Expected result: **80-95% reduction** in telemetry volume.

## Configuration

Edit `bouncer-config.yaml` to tune:
- `aggressive`: 1-10 (default 8, higher = more bouncing)
- `always_bounce`: Patterns to always drop
- `always_allow`: VIP patterns that always pass

## What Gets Bounced

The Bouncer drops:
- Health checks (`/health`, `/ready`, `kube-probe`)
- Favicon requests
- OPTIONS preflight
- DEBUG/TRACE level logs
- Repetitive noise (same error 1000x = 1 sample)

## What Gets Through

The Bouncer allows:
- ERROR and FATAL logs
- Exception traces
- Slow requests (>1s)
- First occurrence of any pattern
- Anything matching VIP rules

## Clean Up

```bash
docker compose down -v
```

---

**You own the data. This lab proves it.**
