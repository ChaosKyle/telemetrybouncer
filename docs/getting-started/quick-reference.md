# Telemetry Bouncer - Quick Reference Card

> **Cut observability costs 80-95% by filtering noise before it hits your backend**

---

## 5-Minute Demo

```bash
git clone https://github.com/ChaosKyle/telemetrybouncer.git
cd telemetrybouncer/lab
./start.sh                    # Start demo environment
# Wait 2 min, then open http://localhost:9090
./generate_load.sh 60         # Generate traffic
./check_savings.sh            # See savings percentage
./stop.sh                     # Clean up
```

---

## Architecture

```
[Apps] → [OTel Collector] → [Bouncer:4317] → [Backend]
                                 ↓
                          [Noise DROPPED]
```

---

## Key URLs (Lab)

| URL | Purpose |
|-----|---------|
| http://localhost:9090 | Bouncer Dashboard |
| http://localhost:8080 | OTel Demo Frontend |
| http://localhost:16686 | Jaeger (filtered traces) |
| http://localhost:8089 | Locust (load control) |

---

## Configuration

```yaml
# bouncer.yaml
rules:
  aggressive: 8              # 1-10, higher = more filtering

  always_bounce:             # Noise patterns (regex)
    - "health.?check"
    - "kube-probe"
    - "favicon"

  always_allow:              # VIP patterns (never filter)
    - "ERROR"
    - "FATAL"
    - "panic"
```

---

## Prometheus Metrics

```
bouncer_savings_percent        # Headline: % of telemetry saved
bouncer_spans_received_total   # Total spans in
bouncer_spans_bounced_total    # Total spans filtered
bouncer_spans_allowed_total    # Total spans forwarded
```

**Scrape endpoint:** `http://bouncer:9090/metrics`

---

## Deployment Options

| Mode | Command | Use Case |
|------|---------|----------|
| **Lab** | `./lab/start.sh` | Demo & evaluation |
| **Agent** | `python agents/python/bouncer.py` | Test rules |
| **Proxy** | Deploy `lab/bouncer_proxy.py` | Production |

---

## ROI Calculator

```
Monthly observability spend:  $________
× Expected bounce rate:       × 0.85
= Monthly savings:            $________
× 12 months:                  = Annual savings
```

---

## DevSecOps Hook

```bash
./agents/python/setup_devsecops.sh
# Now every commit is checked for secrets/vulnerabilities
```

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| Nothing bounced | Increase `aggressive` (try 8) |
| Too much bounced | Add patterns to `always_allow` |
| Connection refused | Check `BOUNCER_UPSTREAM` env var |

---

## Links

- **Repo:** https://github.com/ChaosKyle/telemetrybouncer
- **For SREs:** `docs/getting-started/for-sres.md`
- **For Managers:** `docs/getting-started/for-sre-managers.md`
- **For Directors:** `docs/getting-started/for-directors.md`

---

**Built fast. Built mean. Only the good shit gets through.**
