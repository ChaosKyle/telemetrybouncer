# Getting Started: For SREs

**Filter the noise. Find the signal. Ship faster.**

---

## The Problem You Know Too Well

You're debugging a production issue. You open your observability tool. And you're drowning in:

- Health check logs (every. single. second.)
- Kubernetes probe spam
- Debug logs that should never have made it to prod
- Favicon requests from bots

You spend 20 minutes filtering before you find the one ERROR that matters.

**Telemetry Bouncer fixes this at the source.**

---

## What It Does

```
[Your App] → [OTel Collector] → [Bouncer] → [Only VIPs] → [Your Backend]
                                    ↓
                            [Noise = DROPPED]
```

Bouncer sits inline, processes every span/log, and makes a split-second decision: **bounce or allow**. The garbage never reaches your backend. You only see signal.

---

## 10-Minute Quick Start

### 1. Clone It

```bash
git clone https://github.com/ChaosKyle/telemetrybouncer.git
cd telemetrybouncer
```

### 2. Run the Lab Demo

The lab spins up a full environment with OTel Demo services generating real traffic:

```bash
cd lab
./start.sh
```

Wait for services to start (~2 minutes), then open:

| URL | What It Shows |
|-----|---------------|
| http://localhost:9090 | **Bouncer Dashboard** - watch savings climb |
| http://localhost:8080 | OTel Demo Frontend - generate traffic |
| http://localhost:16686 | Jaeger - what survived the bouncer |
| http://localhost:8089 | Locust - load generation control |

### 3. Generate Load and Watch

```bash
./generate_load.sh 60   # 60 seconds of traffic
./check_savings.sh      # See the numbers
```

You'll see something like:

```
=== BOUNCER SAVINGS ===
Spans received: 12,847
Spans bounced:  10,942
Spans allowed:   1,905
Savings:         85.2%
```

### 4. Explore What Got Bounced

The dashboard shows **Top Bounced Patterns**:

```
NOISE: health         4,231
NOISE: favicon        1,847
NOISE: OPTIONS        2,104
DEFAULT_BOUNCE        2,760
```

These are the patterns from `bouncer-config.yaml`:

```yaml
rules:
  always_bounce:
    - "health"
    - "favicon"
    - "OPTIONS"
  always_allow:
    - "ERROR"
    - "FATAL"
    - "panic"
```

### 5. Clean Up

```bash
./stop.sh
```

---

## Production Deployment

### Option A: Standalone Agent

For testing bounce logic without proxy mode:

```bash
cd agents/python
pip install -r requirements.txt
cp ../../bouncer.yaml.example bouncer.yaml
python bouncer.py
```

### Option B: OTLP Proxy (Recommended)

Point your OTel Collector at Bouncer, Bouncer points at your backend:

```yaml
# Your OTel Collector config
exporters:
  otlp/bouncer:
    endpoint: bouncer:4317
    tls:
      insecure: true

service:
  pipelines:
    traces:
      exporters: [otlp/bouncer]  # Instead of direct to backend
```

Bouncer then forwards filtered telemetry to your actual backend (Jaeger, Tempo, etc.).

### Option C: Sidecar

Run Bouncer as a sidecar in Kubernetes:

```yaml
containers:
  - name: app
    # ... your app
  - name: bouncer
    image: telemetrybouncer:latest
    ports:
      - containerPort: 4317  # OTLP gRPC
    env:
      - name: BOUNCER_UPSTREAM
        value: "tempo.observability:4317"
```

---

## Configuration Deep Dive

### bouncer.yaml

```yaml
llm:
  # Optional - leave empty for rules-only mode
  endpoint: "http://localhost:11434/api/generate"
  model: "llama3"
  timeout_ms: 5000

rules:
  # 1-10: higher = more aggressive bouncing
  aggressive: 8

  # Always bounce these (noise gate)
  always_bounce:
    - "health.?check"
    - "GET /favicon"
    - "OPTIONS /"
    - "kube-probe"
    - "readiness"
    - "liveness"

  # Never bounce these (VIP list) - checked FIRST
  always_allow:
    - "ERROR"
    - "FATAL"
    - "panic"
    - "exception"
    - "5[0-9]{2}"  # HTTP 5xx status codes

  # Drop logs below this level
  min_log_level: 20  # DEBUG=10, INFO=20, WARN=30, ERROR=40

features:
  sanitize: true      # Scrub PII before LLM
  buffer_enabled: true # Buffer on network failure
  metrics_port: 9090
```

### Tuning Aggressiveness

| Level | Behavior | Use Case |
|-------|----------|----------|
| 1-3 | Conservative | Production, risk-averse |
| 4-6 | Moderate | Balanced noise reduction |
| 7-8 | Aggressive | High-volume services |
| 9-10 | Maximum | Dev/staging, cost-critical |

**Start at 5**, watch what gets bounced, tune from there.

---

## Prometheus Metrics

Scrape `bouncer:9090/metrics` for:

```
bouncer_spans_received_total
bouncer_spans_bounced_total
bouncer_spans_allowed_total
bouncer_logs_received_total
bouncer_logs_bounced_total
bouncer_logs_allowed_total
bouncer_savings_percent       # The headline number
bouncer_decision_latency_seconds_bucket
```

Add to your Grafana:

```promql
# Savings percentage
bouncer_savings_percent

# Bounce rate by type
rate(bouncer_spans_bounced_total[5m]) / rate(bouncer_spans_received_total[5m])

# Decision latency P99
histogram_quantile(0.99, rate(bouncer_decision_latency_seconds_bucket[5m]))
```

---

## DevSecOps Hook (Bonus)

Catch secrets before they hit the repo:

```bash
./agents/python/setup_devsecops.sh
```

Now every `git commit` runs through the DevSecOps agent:

```
🚫 BLOCKING ISSUES - COMMIT REJECTED

  [SECRET]
    ❌ AWS access key detected: AKIA... (line 47)
    ❌ API Key detected: api_key=sk-... (line 52)

COMMIT BLOCKED. Fix the issues above and try again.
```

---

## Troubleshooting

### "Nothing's getting bounced"

1. Check aggressiveness level (try 8+)
2. Verify patterns match your telemetry (test with `python bouncer.py`)
3. Ensure traffic is actually flowing through bouncer (check `bouncer_spans_received_total`)

### "Too much is getting bounced"

1. Add critical patterns to `always_allow`
2. Lower aggressiveness
3. Check the dashboard for what's being bounced

### "OTLP connection refused"

```bash
# Check bouncer is running
curl http://localhost:9090/health

# Check upstream is reachable from bouncer
docker exec bouncer curl -v upstream:4317
```

### "LLM not responding"

LLM is optional. If Ollama isn't running, Bouncer falls back to rules-only mode. No LLM = no problem.

---

## Next Steps

1. **Run the lab demo** - See 80%+ savings in 10 minutes
2. **Deploy on one service** - Pick your noisiest service
3. **Tune the rules** - Watch dashboard, adjust patterns
4. **Expand** - Roll out to more services as you prove savings

---

**You own the data. Not Datadog. Not New Relic. Not Grafana Cloud. You.**

Built fast. Built mean. Only the good shit gets through.
