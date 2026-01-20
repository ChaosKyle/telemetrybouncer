#!/bin/bash
#
# Check Bouncer savings stats
#

set -e

BOUNCER_URL="${BOUNCER_URL:-http://localhost:9090}"
JAEGER_URL="${JAEGER_URL:-http://localhost:16686}"

echo "=================================================="
echo "  BOUNCER LAB - SAVINGS REPORT"
echo "=================================================="
echo ""

# Get bouncer stats
STATS=$(curl -s "$BOUNCER_URL/stats" 2>/dev/null)

if [ -z "$STATS" ]; then
    echo "❌ Bouncer not responding at $BOUNCER_URL"
    echo "   Run 'docker compose up -d' first"
    exit 1
fi

# Parse stats
TOTAL_RECV=$(echo "$STATS" | python3 -c "import sys,json; print(json.load(sys.stdin)['totals']['received'])")
TOTAL_BOUNCE=$(echo "$STATS" | python3 -c "import sys,json; print(json.load(sys.stdin)['totals']['bounced'])")
TOTAL_ALLOW=$(echo "$STATS" | python3 -c "import sys,json; print(json.load(sys.stdin)['totals']['allowed'])")
SAVINGS=$(echo "$STATS" | python3 -c "import sys,json; print(json.load(sys.stdin)['savings_percent'])")
UPTIME=$(echo "$STATS" | python3 -c "import sys,json; print(json.load(sys.stdin)['uptime_seconds'])")

SPANS_RECV=$(echo "$STATS" | python3 -c "import sys,json; print(json.load(sys.stdin)['spans']['received'])")
SPANS_BOUNCE=$(echo "$STATS" | python3 -c "import sys,json; print(json.load(sys.stdin)['spans']['bounced'])")
LOGS_RECV=$(echo "$STATS" | python3 -c "import sys,json; print(json.load(sys.stdin)['logs']['received'])")
LOGS_BOUNCE=$(echo "$STATS" | python3 -c "import sys,json; print(json.load(sys.stdin)['logs']['bounced'])")

echo "Uptime: ${UPTIME}s"
echo ""
echo "┌─────────────────────────────────────────────────┐"
echo "│                    SPANS                        │"
echo "├─────────────────────────────────────────────────┤"
printf "│  Received: %10s                           │\n" "$SPANS_RECV"
printf "│  Bounced:  %10s  (noise eliminated)       │\n" "$SPANS_BOUNCE"
printf "│  Allowed:  %10s  (to backend)             │\n" "$((SPANS_RECV - SPANS_BOUNCE))"
echo "└─────────────────────────────────────────────────┘"
echo ""
echo "┌─────────────────────────────────────────────────┐"
echo "│                    LOGS                         │"
echo "├─────────────────────────────────────────────────┤"
printf "│  Received: %10s                           │\n" "$LOGS_RECV"
printf "│  Bounced:  %10s  (noise eliminated)       │\n" "$LOGS_BOUNCE"
printf "│  Allowed:  %10s  (to backend)             │\n" "$((LOGS_RECV - LOGS_BOUNCE))"
echo "└─────────────────────────────────────────────────┘"
echo ""
echo "┌─────────────────────────────────────────────────┐"
echo "│                   TOTALS                        │"
echo "├─────────────────────────────────────────────────┤"
printf "│  Total Received:  %10s                    │\n" "$TOTAL_RECV"
printf "│  Total Bounced:   %10s                    │\n" "$TOTAL_BOUNCE"
printf "│  Total Allowed:   %10s                    │\n" "$TOTAL_ALLOW"
echo "├─────────────────────────────────────────────────┤"
echo "│                                                 │"
printf "│  💰 SAVINGS:       %6s%%                      │\n" "$SAVINGS"
echo "│                                                 │"
echo "└─────────────────────────────────────────────────┘"
echo ""

# Calculate cost savings (estimated)
# Assuming $0.30 per million spans (typical Datadog/NewRelic pricing)
if [ "$TOTAL_BOUNCE" -gt 0 ]; then
    COST_PER_MILLION="0.30"
    BOUNCED_MILLIONS=$(echo "scale=4; $TOTAL_BOUNCE / 1000000" | bc)
    COST_SAVED=$(echo "scale=2; $BOUNCED_MILLIONS * $COST_PER_MILLION" | bc)

    echo "📊 Estimated Cost Impact:"
    echo "   At \$0.30/million spans:"
    printf "   Saved: \$%.2f (so far)\n" "$COST_SAVED"
    echo ""
fi

# Top bounced patterns
echo "🚫 Top Bounced Patterns:"
echo "$STATS" | python3 -c "
import sys, json
data = json.load(sys.stdin)
patterns = data.get('top_bounced_patterns', {})
for p, c in list(patterns.items())[:5]:
    print(f'   {p}: {c}')
" 2>/dev/null || echo "   (none yet)"

echo ""
echo "─────────────────────────────────────────────────"
echo "Dashboard: $BOUNCER_URL"
echo "Jaeger UI: $JAEGER_URL (what survived)"
echo "─────────────────────────────────────────────────"
echo ""
echo "You own the data. This lab proves it."
echo ""
