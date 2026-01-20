# Sales Deck Content - Telemetry Bouncer

Slide-by-slide content for internal presentations and executive decks.

---

## Slide 1: Title

**Telemetry Bouncer**

*Cut Observability Costs 80-95% Without Losing Visibility*

Open Source | OTel Native | MIT Licensed

---

## Slide 2: The Problem

**You're Paying to Store Garbage**

| What You're Storing | Value | % of Volume |
|---------------------|-------|-------------|
| Health checks | Zero | 20-30% |
| Debug logs in prod | Near-zero | 15-25% |
| Probe/readiness spam | Zero | 10-20% |
| Successful transactions | Low | 20-30% |
| **Errors & anomalies** | **High** | **5-15%** |

**Your observability vendor charges per-GB for all of it.**

---

## Slide 3: The Cost

**Observability Spend is Growing 20-40% Annually**

```
Year 1: $300K
Year 2: $390K (+30%)
Year 3: $507K (+30%)
Year 4: $659K (+30%)
Year 5: $857K (+30%)
```

*More services = more telemetry = higher bills*

**Meanwhile, 80-90% of that data is noise nobody reads.**

---

## Slide 4: Why Sampling Doesn't Work

| Approach | What Happens |
|----------|--------------|
| **10% sampling** | 90% of your errors thrown away |
| **Tail sampling** | Complex, still loses data |
| **Bouncer filtering** | 0% of errors lost, 85% of noise gone |

**Sampling is random. Filtering is intelligent.**

---

## Slide 5: The Solution

**Telemetry Bouncer**

OTLP proxy that filters noise before it reaches your backend.

```
[Apps] → [OTel Collector] → [Bouncer] → [Clean Data] → [Backend]
                               ↓
                        [Noise = Never stored]
                        [Never billed]
```

**Simple rules catch simple noise.**

---

## Slide 6: How It Works

**Rule-Based Filtering**

```yaml
rules:
  always_bounce:        # Noise gate
    - "health.?check"
    - "kube-probe"
    - "favicon"
    - "OPTIONS"

  always_allow:         # VIP list (never filtered)
    - "ERROR"
    - "FATAL"
    - "panic"
    - "exception"
```

*VIP list checked first. Critical data always gets through.*

---

## Slide 7: Key Features

| Feature | Benefit |
|---------|---------|
| **Rule-based filtering** | 80% noise reduction with simple regex |
| **LLM-assisted** (optional) | Catch edge cases rules miss |
| **PII sanitization** | Built-in compliance safety |
| **Real-time dashboard** | See exactly what's filtered |
| **Prometheus metrics** | Integrate with existing monitoring |
| **OTLP native** | Works with any OTel backend |

---

## Slide 8: Performance

**Minimal Overhead**

| Metric | Value |
|--------|-------|
| Decision latency | <1ms |
| Throughput | 10K+ spans/second |
| Memory footprint | ~50MB |

*Adds less latency than a network hop.*

---

## Slide 9: The Numbers

**Typical Results**

| Metric | Before | After |
|--------|--------|-------|
| Telemetry volume | 100% | 15% |
| Observability cost | $50K/mo | $7.5K/mo |
| MTTR | X minutes | 0.7X minutes |
| False negatives | N/A | 0 |

**Annual savings: $510K**

---

## Slide 10: ROI Calculator

**Your Numbers**

```
Current monthly observability spend:  $________

Expected bounce rate:                 × 0.85

Monthly savings:                      = $________

Annual savings:                       × 12 = $________
```

*Most teams see 80-95% bounce rates.*

---

## Slide 11: Risk Assessment

| Risk | Mitigation |
|------|------------|
| Filter too much | VIP list ensures critical data passes |
| Performance impact | <1ms latency, tested at scale |
| Operational overhead | Single YAML config, Prometheus metrics |
| Vendor support | Self-hosted, same as any internal tool |
| Data loss | Stateless proxy—remove and data flows direct |

**Rollback time: < 5 minutes**

---

## Slide 12: Compliance

| Requirement | How Bouncer Helps |
|-------------|-------------------|
| **Data minimization** (GDPR) | Less data stored = less to protect |
| **PII handling** | Sanitizer strips PII before export |
| **Data residency** | All processing in your infrastructure |
| **Audit trail** | Dashboard + Prometheus metrics |

*Data never leaves your infrastructure unless you send it.*

---

## Slide 13: Implementation Path

**Low-Risk, High-Reward**

| Week | Action | Risk |
|------|--------|------|
| 1 | Run demo | Zero |
| 2-3 | Pilot one service | Minimal |
| 4 | Review results | Reversible |
| 5+ | Expand to more services | Proven |

*Start small. Prove savings. Expand.*

---

## Slide 14: Competitive Comparison

| Approach | License | Lock-in | Savings |
|----------|---------|---------|---------|
| **Telemetry Bouncer** | MIT (free) | None | 80-95% |
| Vendor "optimization" | Proprietary | High | 10-20% |
| Sampling | N/A | N/A | Random data loss |
| Do nothing | N/A | N/A | 0% |

---

## Slide 15: No Vendor Lock-In

**Open Source. Open Standards.**

- MIT licensed (free forever)
- OTel native (industry standard)
- Works with any OTLP backend
- Remove anytime—data flows direct

**You own the code. You own the data. You own the savings.**

---

## Slide 16: Demo

**See It In Action**

```bash
git clone https://github.com/ChaosKyle/telemetrybouncer
cd telemetrybouncer/lab
./start.sh
```

**Open http://localhost:9090**

Watch savings climb in real-time.

---

## Slide 17: Next Steps

**Three Options**

| Option | Timeline | Investment |
|--------|----------|------------|
| **Run demo** | 30 minutes | Your time |
| **Pilot one service** | 2 weeks | 2-3 engineering hours |
| **Full rollout** | 4-6 weeks | Depends on services |

*Recommendation: Start with demo. If numbers look good, pilot.*

---

## Slide 18: Call to Action

**Ready to Stop Paying for Garbage?**

1. **Today:** Share this with your SRE team
2. **This week:** Run the 30-minute demo
3. **Next week:** Review results and decide on pilot

**Resources:**
- Repo: https://github.com/ChaosKyle/telemetrybouncer
- Docs: https://github.com/ChaosKyle/telemetrybouncer/tree/main/docs

---

## Appendix A: Architecture Deep Dive

```
┌─────────────────────────────────────────────────────────────┐
│                     Telemetry Flow                          │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌─────────┐    ┌─────────────┐    ┌─────────┐    ┌─────┐ │
│  │  Apps   │───▶│ OTel        │───▶│ Bouncer │───▶│Backend│
│  │         │    │ Collector   │    │         │    │     │ │
│  └─────────┘    └─────────────┘    └────┬────┘    └─────┘ │
│                                         │                   │
│                                    ┌────▼────┐              │
│                                    │ Dropped │              │
│                                    │  (85%)  │              │
│                                    └─────────┘              │
└─────────────────────────────────────────────────────────────┘
```

---

## Appendix B: Prometheus Metrics

| Metric | Type | Description |
|--------|------|-------------|
| `bouncer_spans_received_total` | Counter | Total spans in |
| `bouncer_spans_bounced_total` | Counter | Total filtered |
| `bouncer_spans_allowed_total` | Counter | Total forwarded |
| `bouncer_savings_percent` | Gauge | Current savings % |
| `bouncer_decision_latency_seconds` | Histogram | Filter latency |

---

## Appendix C: Configuration Options

```yaml
llm:
  endpoint: ""  # Optional - leave empty for rules-only
  model: "llama3"

rules:
  aggressive: 8  # 1-10
  always_bounce: [...]  # Regex patterns
  always_allow: [...]   # VIP patterns (checked first)

features:
  sanitize: true        # PII scrubbing
  buffer_enabled: true  # Network failure buffer
  metrics_port: 9090    # Dashboard port
```
