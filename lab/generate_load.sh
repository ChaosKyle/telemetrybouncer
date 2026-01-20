#!/bin/bash
#
# Generate load for Bouncer Lab
# Hits the OTel Demo frontend to generate telemetry
#

set -e

FRONTEND_URL="${FRONTEND_URL:-http://localhost:8080}"
DURATION="${1:-60}"
RATE="${2:-10}"

echo "=================================================="
echo "  BOUNCER LAB - LOAD GENERATOR"
echo "=================================================="
echo ""
echo "Frontend: $FRONTEND_URL"
echo "Duration: ${DURATION}s"
echo "Rate: ${RATE} req/s"
echo ""

# Check if frontend is up
if ! curl -s "$FRONTEND_URL" > /dev/null 2>&1; then
    echo "❌ Frontend not responding at $FRONTEND_URL"
    echo "   Run 'docker compose up -d' first"
    exit 1
fi

echo "✅ Frontend is up"
echo ""
echo "Generating load..."
echo ""

# Simple load generation
END=$((SECONDS + DURATION))
COUNT=0
SLEEP_TIME=$(echo "scale=3; 1 / $RATE" | bc)

while [ $SECONDS -lt $END ]; do
    # Hit various endpoints
    curl -s "$FRONTEND_URL/" > /dev/null &
    curl -s "$FRONTEND_URL/api/products" > /dev/null &
    curl -s "$FRONTEND_URL/api/cart" > /dev/null &
    curl -s "$FRONTEND_URL/api/recommendations" > /dev/null &

    COUNT=$((COUNT + 4))

    # Show progress
    ELAPSED=$((SECONDS))
    REMAINING=$((END - SECONDS))
    echo -ne "\r  Requests: $COUNT | Elapsed: ${ELAPSED}s | Remaining: ${REMAINING}s  "

    sleep "$SLEEP_TIME" 2>/dev/null || sleep 0.1
done

echo ""
echo ""
echo "✅ Load generation complete"
echo "   Total requests: $COUNT"
echo ""
echo "Check savings at: http://localhost:9090"
echo ""
