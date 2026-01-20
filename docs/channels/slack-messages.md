# Slack Channel Content - Telemetry Bouncer

Ready-to-post Slack messages for different contexts and audiences.

---

## Announcements

### #engineering - General Announcement

```
🚀 *Telemetry Bouncer* is now available

*What:* Open-source OTLP proxy that filters telemetry noise before it hits your backend
*Why:* Cut observability costs 80-95% without losing visibility into what matters
*How:* Point your OTel Collector at Bouncer → Bouncer filters → Clean data to backend

📊 Demo in 10 minutes:
git clone https://github.com/ChaosKyle/telemetrybouncer && cd telemetrybouncer/lab && ./start.sh

Then open http://localhost:9090 to watch your savings climb.

Docs: https://github.com/ChaosKyle/telemetrybouncer
```

### #sre / #platform - Technical Announcement

```
🛠️ *Telemetry Bouncer* - Filter the noise, keep the signal

Tired of grepping through health check logs to find actual errors?

Bouncer is an OTLP proxy that:
• Bounces health checks, probe spam, debug logs (configurable regex)
• Keeps ERROR, FATAL, panic, exceptions (VIP list)
• Adds <1ms latency, processes 10K+ spans/sec
• Exports Prometheus metrics (`bouncer_savings_percent`)

*Quick test:*
cd lab && ./start.sh && ./generate_load.sh 60

Watch savings hit 85%+ at http://localhost:9090

Config is one YAML file. Remove it anytime and data flows direct.

Repo: https://github.com/ChaosKyle/telemetrybouncer
```

### #leadership / #eng-leadership - Executive Announcement

```
📉 *Cost Reduction Opportunity: Observability*

Problem: We're paying per-GB for telemetry data, and 80-90% is noise (health checks, debug logs, probes).

Solution: *Telemetry Bouncer* - open-source filter that sits between apps and our observability backend.

*Key numbers:*
• 80-95% typical cost reduction
• Zero vendor lock-in (MIT licensed, OTel native)
• Deploy in an afternoon, remove in minutes
• PII sanitization built-in

*ROI example:*
$50K/month observability spend × 85% savings = *$510K/year*

Next step: SRE team to run 30-min demo and report projected savings.

More: https://github.com/ChaosKyle/telemetrybouncer/blob/main/docs/getting-started/for-directors.md
```

---

## Contextual Nudges

### After incident with long MTTR

```
💡 Spent a while finding that error in the logs?

*Telemetry Bouncer* filters the noise so you see signal faster:
• Health checks, probes, debug spam → bounced
• Errors, exceptions, failures → always through

Your logs. Less garbage. Same visibility.

Try it: https://github.com/ChaosKyle/telemetrybouncer
```

### After observability bill review

```
📊 Noticed observability costs in the budget review?

80-90% of telemetry is noise you're paying to store. *Telemetry Bouncer* filters it at the source.

• Open source (MIT) - $0 license cost
• 80-95% volume reduction
• No vendor lock-in
• 30-min demo proves savings

ROI calculator: https://github.com/ChaosKyle/telemetrybouncer/blob/main/docs/getting-started/for-sre-managers.md
```

### For teams with high log volume

```
🔊 Your service is generating a lot of telemetry...

Before it hits Datadog/Grafana Cloud pricing:

*Telemetry Bouncer* can filter:
• Health checks (every second adds up)
• Successful probes (you only care when they fail)
• Debug logs that shouldn't be in prod

Keep the errors. Bounce the noise.

5-min test: https://github.com/ChaosKyle/telemetrybouncer#quick-start
```

---

## Thread Replies / Discussion Starters

### When someone complains about log noise

```
> "I can't find anything in these logs"

Have you tried Telemetry Bouncer? It filters the noise at the source:
https://github.com/ChaosKyle/telemetrybouncer

One YAML config. 80% of the garbage gone.
```

### When someone asks about observability costs

```
> "Why is our Datadog bill so high?"

Most of it is probably noise - health checks, debug logs, probes.

Telemetry Bouncer filters that before it reaches the backend:
• 80-95% volume reduction
• Open source, no additional cost
• Works with any OTel-compatible backend

Demo: https://github.com/ChaosKyle/telemetrybouncer/tree/main/lab
```

### When discussing sampling strategies

```
> "Should we enable 10% sampling?"

Sampling throws away random data, including errors.

Alternative: *Telemetry Bouncer* - filters noise, keeps signal
• Health checks → bounced (100%)
• Errors → kept (100%)
• Debug logs → bounced
• Exceptions → kept

Intelligent filtering > random sampling

https://github.com/ChaosKyle/telemetrybouncer
```

---

## Status Updates (3P Format)

### Weekly Update - Pilot Results

```
*Telemetry Bouncer Pilot - Week 1 Results*

*Progress:*
✅ Deployed to [service-name] production
✅ Processing [X] spans/hour
✅ Dashboard showing real-time savings

*Performance:*
• Savings rate: 87%
• Latency impact: <1ms P99
• Zero false negatives on errors

*Problems:*
• None blocking

*Plan:*
• Continue monitoring through week 2
• Expand to [next-service] if stable
• Present results to leadership Friday

Dashboard: http://bouncer.internal:9090
```

### Monthly Update - Rollout Progress

```
*Telemetry Bouncer Rollout - Month 1*

*Progress:*
✅ 5 services now using Bouncer
✅ $X/month in projected savings
✅ Team feedback positive

*Metrics:*
• Total spans processed: 12.4M
• Total spans bounced: 10.6M (85%)
• Latency impact: 0.8ms average

*Problems:*
• Initial config too aggressive for [service] - adjusted `always_allow` list

*Plan:*
• Expand to remaining high-volume services
• Create standard deployment template
• Document runbook for on-call

Grafana dashboard: [link]
```

---

## Emoji Legend

| Emoji | Use For |
|-------|---------|
| 🚀 | New feature/launch announcement |
| 🛠️ | Technical announcement |
| 📉 | Cost reduction |
| 📊 | Metrics/data |
| 💡 | Suggestion/tip |
| ✅ | Completed item |
| 🔊 | High volume warning |

---

## Channel Targeting

| Channel | Message Type | Tone |
|---------|--------------|------|
| #engineering | General announcement | Balanced |
| #sre, #platform | Technical announcement | Hands-on |
| #leadership | Executive summary | Business value |
| #incidents | Contextual nudge | Helpful |
| #cost-optimization | ROI focused | Numbers |
