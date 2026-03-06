#!/usr/bin/env python3
"""
Telemetry Bouncer - Python Agent
Your telemetry gets bounced at the door. Only the good shit makes it through.
"""

import json
import re
import sys
from pathlib import Path

import yaml
import requests

from sanitize import sanitize


class Bouncer:
    """Main bouncer agent - decides what telemetry gets through."""

    def __init__(self, config_path: str = "bouncer.yaml"):
        self.config = self._load_config(config_path)
        self.stats = {
            "total": 0,
            "bounced": 0,
            "allowed": 0,
            "buffered": 0,
        }

    def _load_config(self, config_path: str) -> dict:
        """Load bouncer configuration."""
        path = Path(config_path)
        if not path.exists():
            # Try example config as fallback
            path = Path("bouncer.yaml.example")

        if not path.exists():
            print("[WARN] No config found, using defaults")
            return self._default_config()

        with open(path) as f:
            return yaml.safe_load(f)

    def _default_config(self) -> dict:
        """Default configuration when no file found."""
        return {
            "llm": {"endpoint": "", "model": "", "api_key": ""},
            "rules": {
                "aggressive": 8,
                "max_buffer_mb": 512,
                "min_log_level": 20,
                "always_bounce": ["health.?check", "kube-probe"],
                "always_allow": ["ERROR", "FATAL", "panic"],
            },
            "features": {"sanitize": True},
        }

    def check_rules(self, entry: str) -> str | None:
        """
        Check entry against rule-based filters.
        Returns: 'BOUNCE', 'ALLOW', or None (needs LLM)
        """
        rules = self.config.get("rules", {})

        # Check always_allow first (VIP list)
        for pattern in rules.get("always_allow", []):
            if re.search(pattern, entry, re.IGNORECASE):
                return "ALLOW"

        # Check always_bounce (noise gate)
        for pattern in rules.get("always_bounce", []):
            if re.search(pattern, entry, re.IGNORECASE):
                return "BOUNCE"

        # No rule matched - needs further evaluation
        return None

    def ask_llm(self, entry: str) -> str:
        """
        Ask LLM for bounce decision.
        Entry should already be sanitized.
        """
        llm_config = self.config.get("llm", {})
        endpoint = llm_config.get("endpoint", "")

        if not endpoint:
            # No LLM configured - default to aggressive bounce
            aggressive = self.config.get("rules", {}).get("aggressive", 5)
            return "BOUNCE" if aggressive > 5 else "ALLOW"

        # TODO: Implement actual LLM call
        # For now, mock the decision
        print(f"[LLM] Would ask: Is this worth money? -> {entry[:50]}...")

        # Mock response based on content
        if any(word in entry.lower() for word in ["error", "fail", "crash"]):
            return "ALLOW"
        return "BOUNCE"

    def decide(self, entry: str) -> str:
        """
        Main decision function.
        Returns: 'BOUNCE', 'ALLOW', or 'BUFFER'
        """
        self.stats["total"] += 1

        # First: check rules
        decision = self.check_rules(entry)
        if decision:
            self._record_decision(decision)
            return decision

        # Second: sanitize and ask LLM
        if self.config.get("features", {}).get("sanitize", True):
            entry = sanitize(entry)

        decision = self.ask_llm(entry)
        self._record_decision(decision)
        return decision

    def _record_decision(self, decision: str):
        """Update stats."""
        if decision == "BOUNCE":
            self.stats["bounced"] += 1
        elif decision == "ALLOW":
            self.stats["allowed"] += 1
        else:
            self.stats["buffered"] += 1

    def get_savings_percent(self) -> float:
        """Calculate percentage of telemetry bounced."""
        if self.stats["total"] == 0:
            return 0.0
        return (self.stats["bounced"] / self.stats["total"]) * 100

    def print_stats(self):
        """Print current stats."""
        print("\n--- Bouncer Stats ---")
        print(f"Total processed: {self.stats['total']}")
        print(f"Bounced (saved): {self.stats['bounced']}")
        print(f"Allowed: {self.stats['allowed']}")
        print(f"Buffered: {self.stats['buffered']}")
        print(f"Savings: {self.get_savings_percent():.1f}%")
        print("---------------------\n")


def main():
    """Run the bouncer agent."""
    print("=" * 50)
    print("  TELEMETRY BOUNCER - Python Agent")
    print("  Your telemetry gets bounced at the door.")
    print("=" * 50)

    bouncer = Bouncer()

    # Demo: process some test entries
    test_entries = [
        "INFO: Health check passed",
        "DEBUG: kube-probe /healthz 200 OK",
        "ERROR: Database connection failed - timeout after 30s",
        "INFO: User 12345678 viewed page /products from 10.0.0.55",
        "WARN: High memory usage detected on worker-3",
        "DEBUG: Cache miss for key user_session_abc123",
        "FATAL: Out of memory - service crash imminent",
        "INFO: GET /favicon.ico 200",
        "ERROR: Payment processing failed for order 9876543",
        "DEBUG: Request completed in 45ms",
    ]

    print("\nProcessing test telemetry...\n")

    for entry in test_entries:
        decision = bouncer.decide(entry)
        icon = "🚫" if decision == "BOUNCE" else "✅" if decision == "ALLOW" else "📦"
        print(f"{icon} [{decision:6}] {entry[:60]}")

    bouncer.print_stats()

    print("Bouncer ready. In production, pipe OTLP data to this agent.")
    print("Built fast. Built mean. Only the good shit gets through.\n")


if __name__ == "__main__":
    main()
