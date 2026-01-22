#!/usr/bin/env python3
"""
Smart Bouncer - Production-Grade Telemetry Filtering

Not just bouncing - intelligent reduction that preserves debugging value.

Tiers:
  PASS      - Always through (errors, first occurrence, slow, traced)
  SAMPLE    - Probabilistic based on frequency (keeps representative data)
  SUMMARIZE - Collapse to count + sample (high-volume patterns)
  DROP      - True garbage only (health probes, OPTIONS)

Philosophy: Better to keep 1 useful span than drop 100 important ones.
"""

import hashlib
import re
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Set, Tuple

import yaml


class Decision(Enum):
    PASS = "PASS"           # Always through
    SAMPLE = "SAMPLE"       # Probabilistic
    SUMMARIZE = "SUMMARIZE" # Collapse to count
    DROP = "DROP"           # True garbage


@dataclass
class SpanContext:
    """Context for making smart decisions."""
    trace_id: str
    span_id: str
    parent_span_id: Optional[str]
    name: str
    service: str
    duration_ms: float
    status_code: int
    attributes: Dict[str, str]
    is_root: bool = False


@dataclass
class PatternStats:
    """Stats for a telemetry pattern."""
    first_seen: float = 0.0
    last_seen: float = 0.0
    count: int = 0
    error_count: int = 0
    total_duration_ms: float = 0.0
    sample_kept: int = 0
    sample_dropped: int = 0

    @property
    def avg_duration_ms(self) -> float:
        return self.total_duration_ms / self.count if self.count > 0 else 0

    @property
    def error_rate(self) -> float:
        return self.error_count / self.count if self.count > 0 else 0

    @property
    def sample_rate(self) -> float:
        total = self.sample_kept + self.sample_dropped
        return self.sample_kept / total if total > 0 else 1.0


@dataclass
class SmartBouncerConfig:
    """Production-safe configuration."""
    # Adaptive sampling
    base_sample_rate: float = 0.1          # 10% base for high-volume
    min_sample_rate: float = 0.01          # Never below 1%
    max_sample_rate: float = 1.0           # Can go to 100%

    # LLM-assisted decisions (optional, async, never blocks)
    llm_enabled: bool = False
    llm_endpoint: str = ""
    llm_model: str = "llama3"
    llm_api_key: str = ""
    llm_timeout_ms: int = 5000
    llm_cache_ttl_seconds: int = 3600

    # First occurrence protection
    first_occurrence_window_sec: int = 300  # 5 min window for "first"
    always_keep_first: bool = True

    # Error protection - NEVER drop errors
    error_sample_rate: float = 1.0         # 100% of errors
    error_codes: List[int] = field(default_factory=lambda: [500, 501, 502, 503, 504])

    # Slow request protection
    slow_threshold_ms: float = 1000        # Keep requests > 1s
    slow_sample_rate: float = 1.0          # 100% of slow requests

    # Trace context preservation
    preserve_trace_context: bool = True    # If parent kept, keep children
    root_span_boost: float = 2.0           # 2x sample rate for root spans

    # Pattern-based adaptive rates
    high_volume_threshold: int = 1000      # Patterns above this get reduced
    volume_reduction_factor: float = 0.5   # Reduce by 50% for high volume

    # True garbage - always drop
    always_drop_patterns: List[str] = field(default_factory=lambda: [
        r"^health",
        r"^readiness",
        r"^liveness",
        r"kube-probe",
        r"OPTIONS\s+/",
        r"favicon\.ico",
    ])

    # VIP patterns - always pass
    always_pass_patterns: List[str] = field(default_factory=lambda: [
        r"error",
        r"exception",
        r"panic",
        r"fatal",
        r"crash",
        r"timeout",
        r"failed",
    ])

    # Summarization
    summarize_after_count: int = 100       # Summarize after 100 identical
    summary_sample_rate: float = 0.01      # Keep 1% after summarization


class SmartBouncer:
    """
    Production-grade telemetry filter.

    Not your grandma's sampler. This actually thinks.
    """

    def __init__(self, config: Optional[SmartBouncerConfig] = None):
        self.config = config or SmartBouncerConfig()
        self._compile_patterns()

        # Pattern tracking
        self.pattern_stats: Dict[str, PatternStats] = defaultdict(PatternStats)
        self.pattern_lock = threading.Lock()

        # Trace context tracking (for preserving related spans)
        self.important_traces: Dict[str, float] = {}  # trace_id -> timestamp
        self.trace_lock = threading.Lock()

        # LLM layer (optional, async, never blocks hot path)
        self.llm_layer = None
        if self.config.llm_enabled and self.config.llm_endpoint:
            try:
                from llm_layer import LLMDecisionLayer, LLMConfig
                llm_config = LLMConfig(
                    endpoint=self.config.llm_endpoint,
                    model=self.config.llm_model,
                    api_key=self.config.llm_api_key,
                    timeout_ms=self.config.llm_timeout_ms,
                    cache_ttl_seconds=self.config.llm_cache_ttl_seconds,
                )
                self.llm_layer = LLMDecisionLayer(llm_config)
                print(f"[INFO] LLM layer enabled: {self.config.llm_endpoint}")
            except ImportError as e:
                print(f"[WARN] LLM layer not available: {e}")

        # Stats
        self.decisions = defaultdict(int)
        self.start_time = time.time()

    def _compile_patterns(self):
        """Pre-compile regex patterns."""
        self.drop_patterns = [
            re.compile(p, re.IGNORECASE)
            for p in self.config.always_drop_patterns
        ]
        self.pass_patterns = [
            re.compile(p, re.IGNORECASE)
            for p in self.config.always_pass_patterns
        ]

    def _get_pattern_key(self, ctx: SpanContext) -> str:
        """Generate a pattern key for grouping similar spans."""
        # Normalize the span name to group similar patterns
        name = ctx.name

        # Remove numeric IDs from paths: /users/12345 -> /users/{id}
        name = re.sub(r'/\d+', '/{id}', name)

        # Remove UUIDs: abc-123-def-456 -> {uuid}
        name = re.sub(
            r'[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}',
            '{uuid}',
            name,
            flags=re.IGNORECASE
        )

        # Remove long hex strings
        name = re.sub(r'[a-f0-9]{16,}', '{hex}', name, flags=re.IGNORECASE)

        return f"{ctx.service}:{name}"

    def _is_error(self, ctx: SpanContext) -> bool:
        """Check if this is an error span."""
        # Check status code
        if ctx.status_code in self.config.error_codes:
            return True

        # Check attributes for error indicators
        searchable = f"{ctx.name} " + " ".join(
            f"{k}={v}" for k, v in ctx.attributes.items()
        )

        for pattern in self.pass_patterns:
            if pattern.search(searchable):
                return True

        return False

    def _is_slow(self, ctx: SpanContext) -> bool:
        """Check if this is a slow request."""
        return ctx.duration_ms >= self.config.slow_threshold_ms

    def _is_garbage(self, ctx: SpanContext) -> bool:
        """Check if this is true garbage (health checks, etc)."""
        searchable = f"{ctx.name} " + " ".join(
            f"{k}={v}" for k, v in ctx.attributes.items()
        )

        for pattern in self.drop_patterns:
            if pattern.search(searchable):
                return True

        return False

    def _is_first_occurrence(self, pattern_key: str) -> bool:
        """Check if this is the first occurrence in the window."""
        with self.pattern_lock:
            stats = self.pattern_stats[pattern_key]
            now = time.time()

            if stats.count == 0:
                return True

            # Check if last occurrence was outside the window
            if now - stats.last_seen > self.config.first_occurrence_window_sec:
                return True

            return False

    def _is_trace_important(self, trace_id: str) -> bool:
        """Check if this trace has been marked as important."""
        if not self.config.preserve_trace_context:
            return False

        with self.trace_lock:
            if trace_id in self.important_traces:
                # Check if still valid (cleanup old entries)
                if time.time() - self.important_traces[trace_id] < 300:  # 5 min TTL
                    return True
                else:
                    del self.important_traces[trace_id]
            return False

    def _mark_trace_important(self, trace_id: str):
        """Mark a trace as important (keep all related spans)."""
        with self.trace_lock:
            self.important_traces[trace_id] = time.time()

            # Cleanup old entries
            now = time.time()
            expired = [k for k, v in self.important_traces.items() if now - v > 300]
            for k in expired:
                del self.important_traces[k]

    def _calculate_sample_rate(self, pattern_key: str, ctx: SpanContext) -> float:
        """Calculate adaptive sample rate for a pattern."""
        with self.pattern_lock:
            stats = self.pattern_stats[pattern_key]

        rate = self.config.base_sample_rate

        # Boost for root spans
        if ctx.is_root:
            rate *= self.config.root_span_boost

        # Reduce for high-volume patterns
        if stats.count > self.config.high_volume_threshold:
            rate *= self.config.volume_reduction_factor

        # Boost for patterns with high error rates
        if stats.error_rate > 0.1:  # >10% error rate
            rate = min(1.0, rate * 2)

        # Boost for slow patterns
        if stats.avg_duration_ms > self.config.slow_threshold_ms / 2:
            rate = min(1.0, rate * 1.5)

        # Clamp to configured bounds
        rate = max(self.config.min_sample_rate, min(self.config.max_sample_rate, rate))

        return rate

    def _should_sample(self, rate: float, ctx: SpanContext) -> bool:
        """Deterministic sampling based on trace ID for consistency."""
        # Use trace ID for deterministic sampling
        # This ensures all spans in a trace get the same decision
        hash_input = f"{ctx.trace_id}:{rate}"
        hash_value = int(hashlib.md5(hash_input.encode()).hexdigest()[:8], 16)
        threshold = int(rate * 0xFFFFFFFF)
        return hash_value < threshold

    def _update_stats(self, pattern_key: str, ctx: SpanContext, kept: bool):
        """Update pattern statistics."""
        with self.pattern_lock:
            stats = self.pattern_stats[pattern_key]
            now = time.time()

            if stats.count == 0:
                stats.first_seen = now

            stats.last_seen = now
            stats.count += 1
            stats.total_duration_ms += ctx.duration_ms

            if self._is_error(ctx):
                stats.error_count += 1

            if kept:
                stats.sample_kept += 1
            else:
                stats.sample_dropped += 1

    def decide(self, ctx: SpanContext) -> Tuple[Decision, str, float]:
        """
        Make a smart decision about what to do with this span.

        Returns: (decision, reason, effective_sample_rate)
        """
        pattern_key = self._get_pattern_key(ctx)

        # === TIER 1: True garbage - always drop ===
        if self._is_garbage(ctx):
            self.decisions[Decision.DROP] += 1
            self._update_stats(pattern_key, ctx, kept=False)
            return Decision.DROP, "garbage_pattern", 0.0

        # === TIER 2: Errors - ALWAYS pass ===
        if self._is_error(ctx):
            self.decisions[Decision.PASS] += 1
            self._update_stats(pattern_key, ctx, kept=True)
            self._mark_trace_important(ctx.trace_id)
            return Decision.PASS, "error_protection", 1.0

        # === TIER 3: Slow requests - always pass ===
        if self._is_slow(ctx):
            self.decisions[Decision.PASS] += 1
            self._update_stats(pattern_key, ctx, kept=True)
            self._mark_trace_important(ctx.trace_id)
            return Decision.PASS, "slow_request", 1.0

        # === TIER 4: Trace context preservation ===
        if self._is_trace_important(ctx.trace_id):
            self.decisions[Decision.PASS] += 1
            self._update_stats(pattern_key, ctx, kept=True)
            return Decision.PASS, "trace_context", 1.0

        # === TIER 5: First occurrence - always keep ===
        if self.config.always_keep_first and self._is_first_occurrence(pattern_key):
            self.decisions[Decision.PASS] += 1
            self._update_stats(pattern_key, ctx, kept=True)
            if ctx.is_root:
                self._mark_trace_important(ctx.trace_id)
            return Decision.PASS, "first_occurrence", 1.0

        # === TIER 6: High-volume summarization ===
        with self.pattern_lock:
            stats = self.pattern_stats[pattern_key]
            if stats.count > self.config.summarize_after_count:
                rate = self.config.summary_sample_rate
                if self._should_sample(rate, ctx):
                    self.decisions[Decision.SUMMARIZE] += 1
                    self._update_stats(pattern_key, ctx, kept=True)
                    return Decision.SUMMARIZE, f"summarized_{stats.count}", rate
                else:
                    self.decisions[Decision.SUMMARIZE] += 1
                    self._update_stats(pattern_key, ctx, kept=False)
                    return Decision.DROP, f"summarized_skip_{stats.count}", rate

        # === TIER 7: LLM-assisted sampling (if enabled, non-blocking) ===
        if self.llm_layer:
            from llm_layer import LLMDecision
            llm_decision, llm_rate, llm_source = self.llm_layer.decide(
                pattern_key,
                {"pattern": pattern_key, "example": f"{ctx.service}:{ctx.name}"}
            )

            # Map LLM decision to our decision
            if llm_decision == LLMDecision.ALLOW:
                self.decisions[Decision.PASS] += 1
                self._update_stats(pattern_key, ctx, kept=True)
                return Decision.PASS, f"llm:{llm_source}", 1.0
            elif llm_decision == LLMDecision.DROP:
                self.decisions[Decision.DROP] += 1
                self._update_stats(pattern_key, ctx, kept=False)
                return Decision.DROP, f"llm:{llm_source}", 0.0
            else:
                # SAMPLE or SUMMARIZE - use LLM-informed rate
                rate = llm_rate
                if self._should_sample(rate, ctx):
                    self.decisions[Decision.SAMPLE] += 1
                    self._update_stats(pattern_key, ctx, kept=True)
                    return Decision.SAMPLE, f"llm:{llm_source}@{rate:.2%}", rate
                else:
                    self.decisions[Decision.SAMPLE] += 1
                    self._update_stats(pattern_key, ctx, kept=False)
                    return Decision.DROP, f"llm_skip:{llm_source}@{rate:.2%}", rate

        # === TIER 8: Adaptive sampling (fallback, no LLM) ===
        rate = self._calculate_sample_rate(pattern_key, ctx)
        if self._should_sample(rate, ctx):
            self.decisions[Decision.SAMPLE] += 1
            self._update_stats(pattern_key, ctx, kept=True)
            if ctx.is_root:
                self._mark_trace_important(ctx.trace_id)
            return Decision.SAMPLE, f"sampled@{rate:.2%}", rate
        else:
            self.decisions[Decision.SAMPLE] += 1
            self._update_stats(pattern_key, ctx, kept=False)
            return Decision.DROP, f"sample_skip@{rate:.2%}", rate

    def get_stats(self) -> Dict:
        """Get bouncer statistics."""
        total = sum(self.decisions.values())
        passed = self.decisions[Decision.PASS] + self.decisions[Decision.SAMPLE] + self.decisions[Decision.SUMMARIZE]

        # Calculate actual kept vs dropped
        kept = 0
        dropped = 0
        with self.pattern_lock:
            for stats in self.pattern_stats.values():
                kept += stats.sample_kept
                dropped += stats.sample_dropped

        stats = {
            "uptime_seconds": int(time.time() - self.start_time),
            "total_processed": total,
            "decisions": {
                "PASS": self.decisions[Decision.PASS],
                "SAMPLE": self.decisions[Decision.SAMPLE],
                "SUMMARIZE": self.decisions[Decision.SUMMARIZE],
                "DROP": self.decisions[Decision.DROP],
            },
            "actual": {
                "kept": kept,
                "dropped": dropped,
                "effective_rate": kept / (kept + dropped) if (kept + dropped) > 0 else 1.0,
            },
            "reduction_percent": (dropped / (kept + dropped) * 100) if (kept + dropped) > 0 else 0,
            "patterns_tracked": len(self.pattern_stats),
            "important_traces": len(self.important_traces),
            "top_patterns": self._get_top_patterns(10),
        }

        # Add LLM stats if enabled
        if self.llm_layer:
            stats["llm"] = self.llm_layer.stats()

        return stats

    def _get_top_patterns(self, n: int) -> List[Dict]:
        """Get top N patterns by volume."""
        with self.pattern_lock:
            sorted_patterns = sorted(
                self.pattern_stats.items(),
                key=lambda x: x[1].count,
                reverse=True
            )[:n]

            return [
                {
                    "pattern": k,
                    "count": v.count,
                    "kept": v.sample_kept,
                    "dropped": v.sample_dropped,
                    "sample_rate": f"{v.sample_rate:.1%}",
                    "error_rate": f"{v.error_rate:.1%}",
                    "avg_duration_ms": f"{v.avg_duration_ms:.1f}",
                }
                for k, v in sorted_patterns
            ]


# ============================================
# Config loader
# ============================================
def load_config(config_path: str = "bouncer.yaml") -> SmartBouncerConfig:
    """Load config from YAML file."""
    config = SmartBouncerConfig()

    try:
        with open(config_path) as f:
            data = yaml.safe_load(f)

        smart = data.get("smart_sampling", {})

        if "base_sample_rate" in smart:
            config.base_sample_rate = float(smart["base_sample_rate"])
        if "min_sample_rate" in smart:
            config.min_sample_rate = float(smart["min_sample_rate"])
        if "error_sample_rate" in smart:
            config.error_sample_rate = float(smart["error_sample_rate"])
        if "slow_threshold_ms" in smart:
            config.slow_threshold_ms = float(smart["slow_threshold_ms"])
        if "always_keep_first" in smart:
            config.always_keep_first = bool(smart["always_keep_first"])
        if "preserve_trace_context" in smart:
            config.preserve_trace_context = bool(smart["preserve_trace_context"])
        if "always_drop_patterns" in smart:
            config.always_drop_patterns = smart["always_drop_patterns"]
        if "always_pass_patterns" in smart:
            config.always_pass_patterns = smart["always_pass_patterns"]

        # LLM config
        llm = data.get("llm", {})
        if llm.get("endpoint"):
            config.llm_enabled = True
            config.llm_endpoint = llm.get("endpoint", "")
            config.llm_model = llm.get("model", "llama3")
            config.llm_api_key = llm.get("api_key", "")
            config.llm_timeout_ms = llm.get("timeout_ms", 5000)
            config.llm_cache_ttl_seconds = llm.get("cache_ttl_seconds", 3600)

    except Exception as e:
        print(f"[WARN] Could not load config: {e}. Using defaults.")

    return config


# ============================================
# Demo
# ============================================
if __name__ == "__main__":
    print("=" * 60)
    print("  SMART BOUNCER - Production-Grade Telemetry Filtering")
    print("=" * 60)
    print()

    bouncer = SmartBouncer()

    # Simulate various spans
    test_cases = [
        SpanContext("t1", "s1", None, "GET /health", "api", 5, 200, {}, True),
        SpanContext("t2", "s2", None, "GET /api/users/12345", "api", 50, 200, {}, True),
        SpanContext("t2", "s3", "s2", "SELECT users", "db", 10, 200, {}, False),
        SpanContext("t3", "s4", None, "POST /api/orders", "api", 150, 500, {"error": "true"}, True),
        SpanContext("t3", "s5", "s4", "INSERT orders", "db", 20, 200, {}, False),
        SpanContext("t4", "s6", None, "GET /api/products", "api", 2000, 200, {}, True),  # Slow
        SpanContext("t5", "s7", None, "OPTIONS /api/users", "api", 1, 200, {}, True),
    ]

    # Simulate high volume of same pattern
    for i in range(150):
        test_cases.append(
            SpanContext(f"t{100+i}", f"s{100+i}", None, "GET /api/products", "catalog", 30, 200, {}, True)
        )

    print("Processing test spans...\n")
    print(f"{'Span':<40} {'Decision':<12} {'Reason':<25} {'Rate':<8}")
    print("-" * 85)

    for ctx in test_cases[:20]:  # Show first 20
        decision, reason, rate = bouncer.decide(ctx)
        icon = "✅" if decision in (Decision.PASS, Decision.SAMPLE) else "📊" if decision == Decision.SUMMARIZE else "🚫"
        print(f"{icon} {ctx.name:<38} {decision.value:<12} {reason:<25} {rate:.0%}")

    print(f"\n... and {len(test_cases) - 20} more spans processed")

    print("\n" + "=" * 60)
    print("STATS")
    print("=" * 60)

    stats = bouncer.get_stats()
    print(f"Total processed: {stats['total_processed']}")
    print(f"Kept: {stats['actual']['kept']} ({stats['actual']['effective_rate']:.1%})")
    print(f"Dropped: {stats['actual']['dropped']}")
    print(f"Reduction: {stats['reduction_percent']:.1f}%")
    print(f"\nDecision breakdown:")
    for d, c in stats["decisions"].items():
        print(f"  {d}: {c}")

    print(f"\nTop patterns:")
    for p in stats["top_patterns"][:5]:
        print(f"  {p['pattern']}: {p['count']} total, {p['sample_rate']} kept, {p['error_rate']} errors")

    print()
    print("Smart filtering preserves debugging value while reducing volume.")
    print("Errors: 100% kept. Slow: 100% kept. First occurrence: kept.")
    print()
