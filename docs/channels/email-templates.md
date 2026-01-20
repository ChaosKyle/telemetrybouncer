# Email Templates - Telemetry Bouncer

Ready-to-send email templates for different audiences and contexts.

---

## Executive Emails

### To: VP Engineering / CTO - Cost Reduction Opportunity

```
Subject: Cut observability costs 80% with open-source tool

Hi [Name],

Quick opportunity I wanted to flag.

We're spending $[X]/month on observability (Datadog/New Relic/etc). Industry data shows 80-90% of that telemetry is noise—health checks, debug logs, probe spam.

There's an open-source tool called Telemetry Bouncer that filters this noise before it reaches our backend. It sits inline as a proxy, bounces the garbage, forwards only signal.

Key points:
• 80-95% typical volume reduction
• MIT licensed ($0)
• OTel native (works with our existing stack)
• Deploys in an afternoon, removes in minutes
• PII sanitization built-in

ROI example: $50K/month × 85% = $510K/year saved

I'd like to have the team run a 30-minute demo and report back on projected savings. Low risk—it's a transparent proxy we can remove anytime.

Worth exploring?

[Your name]

---
More details: https://github.com/ChaosKyle/telemetrybouncer/blob/main/docs/getting-started/for-directors.md
```

### To: Director of Infrastructure - Budget Planning

```
Subject: Observability cost control for next year's budget

Hi [Name],

As we plan next year's infrastructure budget, I wanted to share an approach to control observability costs.

The problem: Our observability spend grows 20-40% annually with service count. Most vendors charge per-GB, and most telemetry is noise.

The solution: Telemetry Bouncer—an open-source OTLP proxy that filters noise at the edge.

What this means for budget planning:
• Current spend: $[X]/year
• Expected savings: 80-85%
• Projected new spend: $[Y]/year
• Implementation cost: ~$0 (open source) + minimal compute

Risk assessment:
• Technical: Low (transparent proxy, removes in minutes)
• Compliance: Positive (PII sanitization, data minimization)
• Vendor: None (MIT licensed, no contract)

Recommended path:
1. Week 1: Team runs demo
2. Week 2-3: Pilot on one high-volume service
3. Week 4: Review results, decide on expansion

Happy to discuss further.

[Your name]
```

---

## Manager Emails

### To: SRE Manager - Team Efficiency Tool

```
Subject: Tool to reduce MTTR and observability costs

Hi [Name],

Found something that might help with two problems at once.

Problem 1: Team spends too much time filtering noise during incidents
Problem 2: Observability costs keep growing

Solution: Telemetry Bouncer

It's an OTLP proxy that filters health checks, debug logs, and probe spam before they reach our backend. Errors and exceptions always get through.

For your team:
• Less noise = faster incident investigation
• MTTR reduction (signal visible immediately)
• One YAML config controls filtering rules

For your budget:
• 80-95% telemetry volume reduction
• Open source (MIT licensed)
• Works with existing OTel setup

The demo takes 30 minutes and shows real savings with simulated traffic.

Want me to schedule a walkthrough with the team?

[Your name]

---
Team guide: https://github.com/ChaosKyle/telemetrybouncer/blob/main/docs/getting-started/for-sre-managers.md
```

### To: Engineering Manager - Pilot Proposal

```
Subject: Proposal: Telemetry Bouncer pilot on [service-name]

Hi [Name],

I'd like to propose a low-risk pilot of Telemetry Bouncer on [service-name].

What it is:
Open-source OTLP proxy that filters telemetry noise before it reaches our observability backend.

Why [service-name]:
• High telemetry volume
• Significant health check / probe traffic
• Good candidate for measuring savings

Pilot plan:
• Week 1: Deploy bouncer as proxy for [service-name] only
• Week 2: Monitor savings, verify no signal loss
• Week 3: Present results, decide on expansion

Success criteria:
• >70% bounce rate (cost savings)
• Zero missed errors/exceptions
• <5ms latency impact

Risk mitigation:
• Transparent proxy—remove config and data flows direct
• VIP list ensures critical patterns always pass
• Dashboard shows exactly what's filtered

Resource ask:
• 2-3 hours engineering time to deploy
• Existing compute (minimal overhead)

If successful, we can expand to other services and realize $[X]/year in savings.

Let me know if you have questions.

[Your name]
```

---

## Technical Emails

### To: SRE Team - New Tool Available

```
Subject: Telemetry Bouncer - filter the noise from your observability stack

Team,

Sharing a tool that solves the "grep through garbage to find errors" problem.

Telemetry Bouncer is an OTLP proxy that filters noise inline:

What it bounces (configurable):
• health.?check, kube-probe, readiness, liveness
• GET /favicon, OPTIONS /
• DEBUG level logs

What it keeps (VIP list):
• ERROR, FATAL, panic, exception
• Any pattern you add to always_allow

How it works:
[App] → [OTel Collector] → [Bouncer:4317] → [Backend]

Try it in 5 minutes:
git clone https://github.com/ChaosKyle/telemetrybouncer
cd telemetrybouncer/lab
./start.sh
# Open http://localhost:9090

Generate load and watch savings:
./generate_load.sh 60
./check_savings.sh

Prometheus metrics available at :9090/metrics for Grafana integration.

Questions? Reply to this thread or check the docs.

[Your name]

---
Docs: https://github.com/ChaosKyle/telemetrybouncer/blob/main/docs/getting-started/for-sres.md
```

### To: Platform Team - Integration Guide

```
Subject: Integrating Telemetry Bouncer into our observability pipeline

Team,

Here's how to integrate Telemetry Bouncer into our existing OTel pipeline.

Current flow:
[Apps] → [OTel Collector] → [Tempo/Loki/Grafana Cloud]

New flow:
[Apps] → [OTel Collector] → [Bouncer] → [Tempo/Loki/Grafana Cloud]

Changes required:

1. Deploy Bouncer (K8s example):
apiVersion: apps/v1
kind: Deployment
metadata:
  name: telemetry-bouncer
spec:
  template:
    spec:
      containers:
      - name: bouncer
        image: telemetrybouncer:latest
        ports:
        - containerPort: 4317
        env:
        - name: BOUNCER_UPSTREAM
          value: "tempo.observability:4317"

2. Update OTel Collector config:
exporters:
  otlp/bouncer:
    endpoint: telemetry-bouncer:4317
    tls:
      insecure: true

service:
  pipelines:
    traces:
      exporters: [otlp/bouncer]

3. Create bouncer.yaml ConfigMap:
rules:
  aggressive: 7
  always_bounce:
    - "health"
    - "readiness"
    - "liveness"
  always_allow:
    - "ERROR"
    - "FATAL"

Monitoring:
• Dashboard: bouncer:9090
• Prometheus metrics: bouncer:9090/metrics
• Key metric: bouncer_savings_percent

Rollback:
Point OTel Collector back at original endpoint. Done.

Let me know when you want to test this in staging.

[Your name]
```

---

## Follow-up Emails

### Pilot Results - Positive

```
Subject: Telemetry Bouncer pilot results: 87% savings

Hi [Name],

Pilot results are in.

Service: [service-name]
Duration: 2 weeks
Outcome: Success

Metrics:
• Spans received: 2.4M
• Spans bounced: 2.1M
• Savings rate: 87%
• Latency impact: 0.7ms average
• Errors missed: 0

Cost projection:
• Current [service-name] cost: $X/month
• Projected with Bouncer: $Y/month
• Annual savings: $Z

Recommendation:
Expand to [list of services] based on telemetry volume.

Full rollout projection:
• Total annual savings: $[X]
• Implementation timeline: 4 weeks

Next steps?

[Your name]

[Attach: Dashboard screenshot showing savings]
```

### Pilot Results - Needs Adjustment

```
Subject: Telemetry Bouncer pilot - adjustment needed

Hi [Name],

Quick update on the pilot.

Issue found:
Some important [specific pattern] logs were being bounced. This is expected behavior—the default rules are aggressive.

Fix applied:
Added "[pattern]" to always_allow list in bouncer.yaml

Current status:
• Savings rate: 78% (down from 87%, but appropriate)
• Zero false negatives since adjustment
• Continuing monitoring

This is the tuning process working as designed. The dashboard made it easy to spot the issue.

Will report final results end of week.

[Your name]
```

---

## Email Subject Line Options

### Announcement
- "Cut observability costs 80% with open-source tool"
- "New tool: Filter telemetry noise before it costs you"
- "Telemetry Bouncer - stop paying for garbage data"

### Pilot Proposal
- "Proposal: Telemetry cost reduction pilot"
- "Low-risk pilot to cut observability spend"
- "[Service] observability optimization proposal"

### Results
- "Telemetry Bouncer pilot: 87% savings"
- "Observability cost reduction results"
- "Pilot success: Ready to expand"

### Urgency
- "Action needed: Observability costs up 30%"
- "Budget impact: Observability filtering decision"
