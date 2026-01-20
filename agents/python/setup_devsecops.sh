#!/bin/bash
#
# Setup DevSecOps Agent - Git Hook Installation
# Installs the pre-commit hook to critique every commit
#

set -e

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
HOOKS_DIR="$REPO_ROOT/.git/hooks"
AGENT_PATH="$REPO_ROOT/agents/python/devsecops.py"
HOOK_PATH="$HOOKS_DIR/pre-commit"

echo "=================================================="
echo "  DEVSECOPS AGENT SETUP"
echo "  Protecting the vision. No bullshit gets through."
echo "=================================================="
echo ""

# Check if we're in a git repo
if [ ! -d "$REPO_ROOT/.git" ]; then
    echo "❌ Error: Not in a git repository"
    echo "   Run this from the root of your git repo"
    exit 1
fi

# Check if agent exists
if [ ! -f "$AGENT_PATH" ]; then
    echo "❌ Error: DevSecOps agent not found at $AGENT_PATH"
    exit 1
fi

# Create hooks directory if it doesn't exist
mkdir -p "$HOOKS_DIR"

# Check if pre-commit hook already exists
if [ -f "$HOOK_PATH" ] && ! grep -q "DevSecOps Agent" "$HOOK_PATH"; then
    echo "⚠️  Warning: pre-commit hook already exists"
    echo "   Backing up to $HOOK_PATH.backup"
    cp "$HOOK_PATH" "$HOOK_PATH.backup"
fi

# Install the hook
cat > "$HOOK_PATH" << 'HOOK_EOF'
#!/bin/bash
#
# DevSecOps Agent - Pre-commit Hook
# Critiques every commit to protect the vision of the community.
#

# Get the directory where the hook is located
HOOK_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(git rev-parse --show-toplevel)"

# Path to the DevSecOps agent
AGENT_PATH="$REPO_ROOT/agents/python/devsecops.py"

# Check if agent exists
if [ ! -f "$AGENT_PATH" ]; then
    echo "[WARN] DevSecOps agent not found at $AGENT_PATH"
    echo "       Skipping pre-commit checks."
    exit 0
fi

# Check if Python is available
if ! command -v python3 &> /dev/null; then
    echo "[WARN] python3 not found. Skipping DevSecOps checks."
    exit 0
fi

# Run the agent on staged changes
cd "$REPO_ROOT"
python3 "$AGENT_PATH" --config "$REPO_ROOT/bouncer.yaml"

# Exit with agent's exit code (1 = blocked, 0 = allowed)
EXIT_CODE=$?

if [ $EXIT_CODE -ne 0 ]; then
    echo ""
    echo "💀 Commit blocked by DevSecOps agent."
    echo "   Fix the issues above and try again."
    exit 1
fi

exit 0
HOOK_EOF

chmod +x "$HOOK_PATH"

echo "✅ DevSecOps agent installed successfully!"
echo ""
echo "The pre-commit hook will now critique every commit for:"
echo "  • Security vulnerabilities (secrets, injection attacks)"
echo "  • Tracking/analytics code (violates 'no tracking' principle)"
echo "  • Philosophy violations (corporate bullshit, vendor lock-in)"
echo "  • Code quality issues (debug code, TODOs, empty handlers)"
echo ""
echo "To test it, try committing a change with a hardcoded secret:"
echo "  echo 'api_key = \"sk_test_1234567890abcdef\"' >> test.py"
echo "  git add test.py"
echo "  git commit -m 'test commit'"
echo ""
echo "Built mean. Built thorough. Protecting the vision."
echo ""

