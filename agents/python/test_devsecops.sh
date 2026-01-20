#!/bin/bash
#
# Test script for DevSecOps Agent
# Creates test files with various issues to demonstrate the agent
#

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
cd "$REPO_ROOT"

echo "=================================================="
echo "  DEVSECOPS AGENT TEST"
echo "=================================================="
echo ""

# Check if agent exists
if [ ! -f "agents/python/devsecops.py" ]; then
    echo "❌ DevSecOps agent not found"
    exit 1
fi

# Create test files with issues
echo "Creating test files with various issues..."

# Test 1: Secret detection
cat > /tmp/test_secret.py << 'EOF'
api_key = "sk_test_FAKE_KEY_FOR_TESTING_0000000"
password = "super_secret_password_123"
EOF

# Test 2: Tracking code
cat > /tmp/test_tracking.py << 'EOF'
import analytics
analytics.track("user_viewed_page", {"user_id": 12345})
google_analytics.track("page_view")
EOF

# Test 3: Security issue
cat > /tmp/test_security.py << 'EOF'
query = "SELECT * FROM users WHERE id = " + user_input
subprocess.run("rm -rf /tmp/" + user_input)
EOF

# Test 4: Clean code (should pass)
cat > /tmp/test_clean.py << 'EOF'
def process_data(data):
    """Process telemetry data."""
    if not data:
        return None
    return data.upper()
EOF

echo ""
echo "Test 1: Secret Detection"
echo "------------------------"
git diff --no-index /dev/null /tmp/test_secret.py 2>/dev/null | python3 agents/python/devsecops.py --config bouncer.yaml.example 2>&1 | head -20
echo ""

echo "Test 2: Tracking Code"
echo "---------------------"
git diff --no-index /dev/null /tmp/test_tracking.py 2>/dev/null | python3 agents/python/devsecops.py --config bouncer.yaml.example 2>&1 | head -20
echo ""

echo "Test 3: Security Issues"
echo "----------------------"
git diff --no-index /dev/null /tmp/test_security.py 2>/dev/null | python3 agents/python/devsecops.py --config bouncer.yaml.example 2>&1 | head -20
echo ""

# Cleanup
rm -f /tmp/test_*.py

echo "Tests complete!"
echo ""
echo "To test with actual git commits:"
echo "  1. Install the hook: ./agents/python/setup_devsecops.sh"
echo "  2. Create a test file with issues"
echo "  3. git add <file>"
echo "  4. git commit -m 'test'"
echo "  5. Watch the agent critique your commit"

