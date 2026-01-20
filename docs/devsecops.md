# DevSecOps Agent

**Critiques every commit to protect the vision of the community. Built mean. Built thorough.**

---

## Overview

The DevSecOps agent is your gatekeeper. It runs on every commit and mercilessly critiques your code for:

- **Security vulnerabilities** - Secrets, injection attacks, insecure code
- **Tracking violations** - Analytics, phone-home code (violates "no tracking" principle)
- **Philosophy violations** - Corporate bullshit, vendor lock-in, data ownership issues
- **Code quality** - Debug code, TODOs, empty exception handlers

When it finds blocking issues, **your commit gets bounced**. Fix it and try again.

## Installation

### Quick Setup

```bash
# From the repo root
./agents/python/setup_devsecops.sh
```

This installs a git pre-commit hook that runs automatically on every commit.

### Manual Setup

```bash
# Copy the hook manually
cp agents/python/devsecops.py .git/hooks/pre-commit
chmod +x .git/hooks/pre-commit
```

## Configuration

Add to your `bouncer.yaml`:

```yaml
devsecops:
  strict: true
  block_on_secrets: true          # Block commits with hardcoded secrets
  block_on_tracking: true         # Block commits with tracking code
  block_on_philosophy_violations: true  # Block philosophy violations
```

## What Gets Blocked

### BLOCKING Issues (Commit Rejected)

- **Hardcoded secrets**: API keys, passwords, tokens, private keys
- **Security vulnerabilities**: SQL injection, command injection
- **Tracking code**: Google Analytics, Mixpanel, Sentry tracking, phone-home
- **Philosophy violations**: Data leaving infrastructure, vendor lock-in

### WARNINGS (Commit Allowed, But Review)

- **Debug code**: `print()`, `console.log()`, `pdb.set_trace()`
- **TODOs/FIXMEs**: Unfinished work
- **Code quality**: Empty exception handlers, large commits
- **Corporate speak**: Enterprise buzzwords (warning only)

## Usage

### Automatic (Pre-commit Hook)

The hook runs automatically when you commit:

```bash
git add .
git commit -m "your message"
# DevSecOps agent runs automatically
```

### Manual Analysis

Analyze staged changes:

```bash
python3 agents/python/devsecops.py
```

Analyze a specific commit:

```bash
python3 agents/python/devsecops.py --commit abc123def
```

## Examples

### Example: Secret Detection

```bash
# Add a file with a secret
echo 'api_key = "sk_live_1234567890abcdef"' > config.py
git add config.py
git commit -m "add config"

# Output:
# 🚫 BLOCKING ISSUES - COMMIT REJECTED
#   [SECRET]
#     ❌ API Key detected: api_key=[SECRET] (line 1)
#
# 💀 Commit blocked by DevSecOps agent.
```

### Example: Tracking Code

```bash
# Add tracking code
echo 'analytics.track("user_viewed_page")' > app.js
git add app.js
git commit -m "add analytics"

# Output:
# 🚫 BLOCKING ISSUES - COMMIT REJECTED
#   [PHILOSOPHY]
#     ❌ Tracking function call: Violates 'no tracking' principle
#
# 💀 Commit blocked by DevSecOps agent.
```

### Example: Clean Commit

```bash
git add clean_code.py
git commit -m "refactor: improve error handling"

# Output:
# ✅ Commit looks clean. Ship it.
```

## Philosophy Enforcement

The agent enforces Telemetry Bouncer's core principles:

1. **Data Ownership** - YOU own the data, not vendors
2. **No Tracking** - Zero analytics, zero phone-home
3. **No Corporate Bullshit** - Keep it real, no enterprise speak
4. **No Vendor Lock-in** - Open standards, portable code
5. **Security First** - No secrets, no vulnerabilities

## Bypassing Checks (Not Recommended)

If you absolutely must bypass (e.g., for emergency hotfixes):

```bash
git commit --no-verify -m "emergency fix"
```

**Warning**: Only do this if you understand the risks. The agent exists to protect the vision.

## Integration with CI/CD

You can also run the agent in CI/CD pipelines:

```yaml
# GitHub Actions example
- name: Run DevSecOps Agent
  run: |
    pip install -r agents/python/requirements.txt
    python3 agents/python/devsecops.py --commit ${{ github.sha }}
```

## Customization

The agent uses regex patterns and rule-based checks. To customize:

1. Edit `agents/python/devsecops.py` - modify the check methods
2. Add patterns to `prompts/bouncer_prompts.json` - extend LLM prompts (if using LLM mode)

## Troubleshooting

### Hook Not Running

```bash
# Check if hook exists and is executable
ls -la .git/hooks/pre-commit
chmod +x .git/hooks/pre-commit
```

### Python Not Found

```bash
# Install Python 3.8+ or update PATH
which python3
```

### Agent Not Found

```bash
# Run from repo root
cd /path/to/telemetrybouncer
python3 agents/python/devsecops.py
```

---

**Built mean. Built thorough. Protecting the vision. No corporate bullshit gets through.**

