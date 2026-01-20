# In-App Messaging Content - Telemetry Bouncer

Contextual messages for integration into observability dashboards, CLIs, and tools.

---

## Dashboard Annotations

### Grafana Annotation - Launch

```json
{
  "dashboardUID": "observability-overview",
  "time": 1704067200000,
  "timeEnd": 1704067200000,
  "tags": ["launch", "cost-optimization"],
  "text": "Telemetry Bouncer deployed. Expected savings: 80-85%"
}
```

### Grafana Annotation - Milestone

```json
{
  "dashboardUID": "observability-overview",
  "time": 1704672000000,
  "tags": ["milestone", "bouncer"],
  "text": "Bouncer: 1M spans filtered, 850K bounced (85% savings)"
}
```

---

## Tooltips (10-20 words)

### On High Telemetry Volume

```
High telemetry volume detected. Telemetry Bouncer can filter noise and reduce costs.
```

### On Cost Dashboard

```
80% of this cost is noise. Bouncer filters health checks and debug logs automatically.
```

### On Log Search

```
Searching through noise? Bouncer filters garbage at the source so you see signal.
```

### On Slow Query

```
Query slow due to data volume. Bouncer reduces telemetry 80-95% without losing errors.
```

---

## Feature Cards (50-100 words)

### Cost Optimization Card

```
## Telemetry Bouncer

**Reduce observability costs by 80-95%**

You're paying to store health checks, debug logs, and probe spam.
Bouncer filters this noise before it reaches your backend.

• Works with your existing OTel setup
• Keeps errors, bounces garbage
• Open source (MIT licensed)

[Try the demo] [Learn more]
```

### Signal-to-Noise Card

```
## Filter the Noise

**Stop grepping through garbage**

Telemetry Bouncer removes health checks, probes, and debug spam
from your observability data. Errors always get through.

• 80% less data to search
• MTTR drops when signal is visible
• One YAML config controls filtering

[Configure rules] [View dashboard]
```

### New Feature Card

```
## New: Smart Telemetry Filtering

**Bouncer is now available**

Filter noise before it costs you:
• Health checks → bounced
• Errors → kept
• Debug spam → bounced
• Exceptions → kept

Same visibility. 80% less cost.

[Get started] [Read docs]
```

---

## CLI Messages

### Post-Install Welcome

```
╔══════════════════════════════════════════════════════════════╗
║  TELEMETRY BOUNCER                                           ║
║  Your telemetry gets bounced at the door.                    ║
╠══════════════════════════════════════════════════════════════╣
║                                                              ║
║  Quick Start:                                                ║
║    1. cp bouncer.yaml.example bouncer.yaml                   ║
║    2. Edit bouncer.yaml with your rules                      ║
║    3. Run: python agents/python/bouncer.py                   ║
║                                                              ║
║  Lab Demo:                                                   ║
║    cd lab && ./start.sh                                      ║
║    Open http://localhost:9090                                ║
║                                                              ║
║  Docs: https://github.com/ChaosKyle/telemetrybouncer         ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
```

### After First Run

```
══════════════════════════════════════════════════════════════
  BOUNCER STATS
══════════════════════════════════════════════════════════════

  Processed:  1,247 entries
  Bounced:    1,059 (85%)
  Allowed:      188 (15%)

  Top bounced patterns:
    NOISE: health      423
    NOISE: kube-probe  312
    DEFAULT_BOUNCE     324

══════════════════════════════════════════════════════════════
  You just saved 85% of your telemetry volume.
  Imagine that on your monthly bill.
══════════════════════════════════════════════════════════════
```

### Lab Demo Complete

```
══════════════════════════════════════════════════════════════
  LAB DEMO COMPLETE
══════════════════════════════════════════════════════════════

  Services processed:
    ✓ frontend
    ✓ productcatalogservice
    ✓ cartservice
    ✓ checkoutservice
    ✓ currencyservice
    ✓ emailservice
    ✓ paymentservice
    ✓ shippingservice

  Results:
    Spans received:  12,847
    Spans bounced:   10,942
    Savings:         85.2%

  ROI Calculator:
    Your monthly bill × 0.85 = Annual savings

  Next steps:
    1. Try on one of your services
    2. Tune the rules in bouncer.yaml
    3. Expand to more services

══════════════════════════════════════════════════════════════
  Built fast. Built mean. Only the good shit gets through.
══════════════════════════════════════════════════════════════
```

---

## Error Messages with Value Prop

### Connection Error

```
[WARN] Upstream connection failed: jaeger:4317

Bouncer is buffering telemetry locally.
When upstream recovers, buffered data will be forwarded.

This is why buffer_enabled: true matters.
```

### Config Error

```
[ERROR] Invalid bouncer.yaml: missing 'rules' section

Example config:
  rules:
    aggressive: 7
    always_bounce: ["health", "favicon"]
    always_allow: ["ERROR", "FATAL"]

See: https://github.com/ChaosKyle/telemetrybouncer/blob/main/bouncer.yaml.example
```

### High Aggressiveness Warning

```
[WARN] Aggressiveness set to 10 (maximum)

At this level, most telemetry will be bounced unless it matches
the always_allow VIP list.

Current VIP patterns: ERROR, FATAL, panic, exception

Consider starting at 7-8 and adjusting based on dashboard feedback.
```

---

## Contextual Suggestions

### After User Searches Logs Multiple Times

```
💡 Spending time filtering logs?

You've searched 12 times in the last hour.
Telemetry Bouncer can filter noise at the source so you see signal faster.

[Learn more] [Not now]
```

### After High Telemetry Bill

```
💡 Telemetry costs spiked this month

We noticed a 25% increase in telemetry volume.
Bouncer typically reduces volume by 80-95% by filtering noise.

[Calculate savings] [Dismiss]
```

### After Long Incident

```
💡 That incident took a while

MTTR was 47 minutes. Industry benchmark: 15 minutes.

Telemetry Bouncer filters health check noise so errors are visible immediately.
Teams report 30% MTTR improvement.

[Try it] [Not interested]
```

---

## Notification Banners

### Informational

```
ℹ️ Telemetry Bouncer v1.2 released - now with metrics pass-through
   [View changelog]
```

### Success

```
✅ Bouncer processed 1M spans this week, saved 850K (85%)
   [View dashboard]
```

### Warning

```
⚠️ Bouncer savings dropped to 60% - review always_allow patterns
   [Review config]
```

### Achievement

```
🎉 Milestone: $10K saved this month with Telemetry Bouncer
   [Share with team]
```

---

## Empty States

### No Data Yet

```
No telemetry processed yet.

To start filtering:
1. Point your OTel Collector at bouncer:4317
2. Watch the dashboard update in real-time

Or run the lab demo:
  cd lab && ./start.sh
```

### Dashboard No Data

```
Waiting for telemetry...

Bouncer is running on :4317 (gRPC) and :4318 (HTTP).

Send OTLP data to see filtering in action.

Test with: ./generate_load.sh 30
```
