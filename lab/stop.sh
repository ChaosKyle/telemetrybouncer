#!/bin/bash
#
# Stop Bouncer Lab
#

set -e

cd "$(dirname "$0")"

echo "Stopping Bouncer Lab..."
docker compose down -v

echo ""
echo "✅ Lab stopped and volumes cleaned"
echo ""
