# Quick Start

Get Telemetry Bouncer running in 2 minutes.

## Prerequisites

- Python 3.8+ OR Go 1.21+
- A telemetry source (your app, OTEL collector, etc.)

## Setup

```bash
# 1. Clone the repo
git clone https://github.com/ChaosKyle/telemetrybouncer.git
cd telemetrybouncer

# 2. Copy and edit config
cp bouncer.yaml.example bouncer.yaml
```

Edit `bouncer.yaml` with your settings:
- Set your LLM endpoint (or leave empty for rules-only mode)
- Adjust aggressiveness level (1-10, default 8)
- Add your exporter endpoints

## Run the Python Agent

```bash
cd agents/python
pip install -r requirements.txt
python bouncer.py
```

## Run the Go Agent

```bash
cd agents/go
go run main.go
```

The Go agent exposes:
- `GET /health` - Health check
- `POST /bounce` - Evaluate telemetry
- `GET /stats` - Current stats

## Test It

```bash
# Hit the Go agent
curl http://localhost:8080/health

# Test a bounce decision
curl -X POST http://localhost:8080/bounce \
  -H "Content-Type: application/json" \
  -d '{"entry": "DEBUG: healthcheck passed", "level": "DEBUG"}'
```

## View the Dashboard

Open `dashboard/index.html` in your browser. Click START to see live stats.

## Next Steps

1. Point your OTEL collector at the bouncer
2. Configure your rules in `bouncer.yaml`
3. Watch your observability bill drop

---

**You own the data. Not Datadog. Not New Relic. Not Grafana Cloud. Not us. YOU.**
