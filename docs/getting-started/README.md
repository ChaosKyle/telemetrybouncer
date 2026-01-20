# Getting Started with Telemetry Bouncer

Welcome to Telemetry Bouncer. Choose the guide that matches your role.

---

## Guides by Role

| Role | Guide | Focus |
|------|-------|-------|
| **SRE / Engineer** | [for-sres.md](for-sres.md) | Hands-on implementation, commands, configuration |
| **SRE Manager** | [for-sre-managers.md](for-sre-managers.md) | Team rollout, ROI calculation, talking points |
| **Director / Executive** | [for-directors.md](for-directors.md) | Business case, cost analysis, risk assessment |

---

## Quick Links

| Resource | Description |
|----------|-------------|
| [Quick Reference](quick-reference.md) | One-page cheat sheet |
| [Capability Value Map](capability-value-map.yaml) | Full feature-to-benefit mapping |
| [Quick Start](../quickstart.md) | Original technical quick start |
| [DevSecOps Docs](../devsecops.md) | Security agent documentation |

---

## The 30-Second Pitch

**Problem:** You're paying per-GB for observability data, and 80-90% of it is noise—health checks, debug logs, probe spam.

**Solution:** Telemetry Bouncer filters noise at the edge before it reaches your backend.

**Result:** 80-95% cost reduction. Same visibility into what matters.

**Risk:** Zero. It's a proxy. Remove it anytime and data flows direct.

---

## Start Here

```bash
# Clone
git clone https://github.com/ChaosKyle/telemetrybouncer.git
cd telemetrybouncer/lab

# Run demo
./start.sh
# Open http://localhost:9090 (dashboard)

# Generate traffic
./generate_load.sh 60

# See savings
./check_savings.sh

# Clean up
./stop.sh
```

---

## Questions?

- **Technical:** See [for-sres.md](for-sres.md)
- **Team/Process:** See [for-sre-managers.md](for-sre-managers.md)
- **Business Case:** See [for-directors.md](for-directors.md)
- **Issues:** https://github.com/ChaosKyle/telemetrybouncer/issues
