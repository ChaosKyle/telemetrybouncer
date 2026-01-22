# Telemetry Bouncer

**Your telemetry gets bounced at the door. Only the good shit makes it through.**

---

## The Problem

You're hemorrhaging money. Every log line, every trace, every metric — it all costs. Datadog, New Relic, Grafana Cloud... they're draining your wallet while you ship 99% noise. Debug logs in prod? That's wallet rape. Verbose traces nobody reads? Pure bullshit burning cash.

Your observability bill is out of control because you're paying to store garbage.

## How It Works

Telemetry Bouncer is the edge guard for your telemetry pipeline. It sits between your apps and your observability backend, and it **bounces the worthless shit** before it ever hits the wire.

```
[Your App] → [Bouncer Agent] → [Only VIP Data] → [Your Backend]
                   ↓
            [Noise = DROPPED]
```

**Three modes:**
1. **Rule-based** – Fast, dumb, regex-powered gate. Blocks the obvious garbage.
2. **LLM-assisted** – Optional smart layer. Asks an LLM: "Is this worth money?" Data gets sanitized before any LLM sees it.
3. **Hybrid** – Rules first, LLM for edge cases. Best of both.

OpenTelemetry compatible. Plugs into your existing stack. No vendor lock-in.

## Goals

- **Bounce 80–99% of telemetry noise** before it costs you
- **OpenTelemetry native** – works with what you already have
- **Optional LLM brain** – smart decisions, sanitized inputs
- **Multi-language agents** – Python and Go to start
- **Local buffer fallback** – network dies, data survives
- **Simple dark dashboard** – see what's getting bounced in real-time
- **Zero corporate bullshit** – MIT licensed, no tracking, no phone-home

## Quick Start

```bash
# Clone it
git clone https://github.com/ChaosKyle/telemetrybouncer.git
cd telemetrybouncer

# Configure it
cp bouncer.yaml.example bouncer.yaml
# Edit bouncer.yaml with your settings

# Run it (Python agent)
pip install -r agents/python/requirements.txt
python agents/python/bouncer.py

# Or run the Go agent
cd agents/go
go run main.go
```

See [docs/quickstart.md](docs/quickstart.md) for the full guide.

## DevSecOps Agent

**Critiques every commit to protect the vision. Built mean. Built thorough.**

The DevSecOps agent runs on every commit and mercilessly checks for:
- **Security vulnerabilities** - Secrets, injection attacks, insecure code
- **Tracking violations** - Analytics, phone-home (violates "no tracking" principle)
- **Philosophy violations** - Corporate bullshit, vendor lock-in, data ownership issues
- **Code quality** - Debug code, TODOs, empty exception handlers

```bash
# Install the git hook
./agents/python/setup_devsecops.sh

# Now every commit gets critiqued automatically
git commit -m "your changes"
```

See [docs/devsecops.md](docs/devsecops.md) for full documentation.

## Lab: See It In Action

**Test Bouncer with real telemetry from OpenTelemetry Demo.**

```bash
cd lab
./start.sh

# Open in browser:
# - http://localhost:8080  - OTel Demo (generate traffic)
# - http://localhost:9090  - Bouncer dashboard (watch savings)
# - http://localhost:16686 - Jaeger (what survived)

# Generate load and check savings
./generate_load.sh 60
./check_savings.sh

# Clean up
./stop.sh
```

Smart filtering with guarantees: 100% errors kept, trace context preserved, never below 1% sampling. Expected reduction: **40-70%** while keeping full debugging value.

See [lab/README.md](lab/README.md) for full lab documentation.

## Philosophy

**You own the data. Not Datadog. Not New Relic. Not Grafana Cloud. Not us. YOU.**

We don't want your telemetry. We don't phone home. We don't track shit. This tool exists to put you back in control of what leaves your infrastructure and what gets bounced at the door.

The observability vendors got fat charging per-GB while you shipped debug logs to prod. Time to put those dumb agents on a leash.

---

**Built fast. Built mean. Pinning @elonmusk — ship harder.**
