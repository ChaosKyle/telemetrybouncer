#!/bin/bash
#
# Start Bouncer Lab
# One command to rule them all
#

set -e

cd "$(dirname "$0")"

echo "=================================================="
echo "  TELEMETRY BOUNCER LAB"
echo "  Testing with OpenTelemetry Demo"
echo "=================================================="
echo ""

# Check docker
if ! command -v docker &> /dev/null; then
    echo "❌ Docker not found. Install Docker first."
    exit 1
fi

if ! docker compose version &> /dev/null; then
    echo "❌ Docker Compose not found. Install Docker Compose first."
    exit 1
fi

echo "🚀 Starting services..."
echo ""

docker compose up -d --build

echo ""
echo "⏳ Waiting for services to be ready..."
sleep 10

# Check services
echo ""
echo "Checking services..."

check_service() {
    local name=$1
    local url=$2
    if curl -s "$url" > /dev/null 2>&1; then
        echo "  ✅ $name"
        return 0
    else
        echo "  ⏳ $name (starting...)"
        return 1
    fi
}

for i in {1..30}; do
    ALL_UP=true
    check_service "Frontend" "http://localhost:8080" || ALL_UP=false
    check_service "Bouncer" "http://localhost:9090" || ALL_UP=false
    check_service "Jaeger" "http://localhost:16686" || ALL_UP=false

    if $ALL_UP; then
        break
    fi
    sleep 2
done

echo ""
echo "=================================================="
echo "  LAB IS READY"
echo "=================================================="
echo ""
echo "  🛒 OTel Demo:    http://localhost:8080"
echo "  🚪 Bouncer:      http://localhost:9090"
echo "  🔍 Jaeger:       http://localhost:16686"
echo "  🦗 Locust:       http://localhost:8089"
echo "  📊 Prometheus:   http://localhost:9091"
echo ""
echo "Quick commands:"
echo "  ./generate_load.sh 60    # Generate 60s of load"
echo "  ./check_savings.sh       # Check savings stats"
echo "  docker compose logs -f bouncer  # Watch bouncer"
echo "  docker compose down      # Stop everything"
echo ""
echo "=================================================="
echo "Your telemetry gets bounced at the door."
echo "Watch the savings rack up."
echo "=================================================="
echo ""
