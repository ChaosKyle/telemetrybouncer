"""
SmartBouncer - Production-Grade Telemetry Filtering Engine.

Tiered decision system:
  PASS      - Always through (errors, first occurrence, slow, traced)
  SAMPLE    - Probabilistic based on frequency (keeps representative data)
  SUMMARIZE - Heavy reduction for high-volume patterns (keeps ~1% as representative)
  DROP      - True garbage only (health probes, OPTIONS)

Note on SUMMARIZE: This does NOT aggregate or collapse spans. It applies a very
low sample rate to high-volume patterns, keeping a representative subset. The
forwarded spans are unchanged - this is a sampling decision, not a transformation.

Deadlock-safe: Uses threading.RLock for pattern state to allow reentrant access
from the summarize tier.
"""

import hashlib
import re
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple

from telemetrybouncer.config import BouncerConfig, SamplingConfig


class Decision(Enum):
    PASS = "PASS"
    SAMPLE = "SAMPLE"
    SUMMARIZE = "SUMMARIZE"
    DROP = "DROP"


@dataclass
class SpanContext:
    """Context for making smart decisions about a span."""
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


class SmartBouncer:
    """
    Production-grade telemetry filter.

    Thread-safe. Uses RLock for pattern state to prevent deadlocks
    in the summarize path where decide() holds the lock and calls
    _update_stats() which also needs the lock.
    """

    def __init__(self, config: Optional[BouncerConfig] = None):
        self.config = config or BouncerConfig()
        self._sampling = self.config.sampling
        self._compile_patterns()

        # Pattern tracking - RLock to allow reentrant locking (critical for summarize tier)
        self.pattern_stats: Dict[str, PatternStats] = defaultdict(PatternStats)
        self.pattern_lock = threading.RLock()

        # Trace context tracking
        self.important_traces: Dict[str, float] = {}
        self.trace_lock = threading.Lock()

        # LLM layer (optional)
        self.llm_layer = None
        if self.config.llm.enabled and self.config.llm.endpoint:
            try:
                from telemetrybouncer.llm import LLMDecisionLayer
                self.llm_layer = LLMDecisionLayer(self.config.llm)
            except ImportError:
                pass

        # Decision counters
        self.decisions: Dict[Decision, int] = defaultdict(int)
        self.start_time = time.time()

    def _compile_patterns(self):
        self.drop_patterns = [
            re.compile(p, re.IGNORECASE)
            for p in self._sampling.always_drop_patterns
        ]
        self.pass_patterns = [
            re.compile(p, re.IGNORECASE)
            for p in self._sampling.always_pass_patterns
        ]

    def _get_pattern_key(self, ctx: SpanContext) -> str:
        name = ctx.name
        # Order matters: UUIDs first, then hex strings, then numeric IDs
        name = re.sub(
            r'[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}',
            '{uuid}', name, flags=re.IGNORECASE
        )
        name = re.sub(r'[a-f0-9]{16,}', '{hex}', name, flags=re.IGNORECASE)
        name = re.sub(r'/\d+', '/{id}', name)
        return f"{ctx.service}:{name}"

    def _is_error(self, ctx: SpanContext) -> bool:
        if ctx.status_code in self._sampling.error_codes:
            return True
        searchable = f"{ctx.name} " + " ".join(
            f"{k}={v}" for k, v in ctx.attributes.items()
        )
        for pattern in self.pass_patterns:
            if pattern.search(searchable):
                return True
        return False

    def _is_slow(self, ctx: SpanContext) -> bool:
        return ctx.duration_ms >= self._sampling.slow_threshold_ms

    def _is_garbage(self, ctx: SpanContext) -> bool:
        searchable = f"{ctx.name} " + " ".join(
            f"{k}={v}" for k, v in ctx.attributes.items()
        )
        for pattern in self.drop_patterns:
            if pattern.search(searchable):
                return True
        return False

    def _is_first_occurrence(self, pattern_key: str) -> bool:
        with self.pattern_lock:
            stats = self.pattern_stats[pattern_key]
            now = time.time()
            if stats.count == 0:
                return True
            if now - stats.last_seen > self._sampling.first_occurrence_window_sec:
                return True
            return False

    def _is_trace_important(self, trace_id: str) -> bool:
        if not self._sampling.preserve_trace_context:
            return False
        with self.trace_lock:
            if trace_id in self.important_traces:
                if time.time() - self.important_traces[trace_id] < 300:
                    return True
                else:
                    del self.important_traces[trace_id]
            return False

    def _mark_trace_important(self, trace_id: str):
        with self.trace_lock:
            self.important_traces[trace_id] = time.time()
            now = time.time()
            expired = [k for k, v in self.important_traces.items() if now - v > 300]
            for k in expired:
                del self.important_traces[k]

    def _calculate_sample_rate(self, pattern_key: str, ctx: SpanContext) -> float:
        with self.pattern_lock:
            stats = self.pattern_stats[pattern_key]

        rate = self._sampling.base_sample_rate

        if ctx.is_root:
            rate *= self._sampling.root_span_boost

        if stats.count > self._sampling.high_volume_threshold:
            rate *= self._sampling.volume_reduction_factor

        if stats.error_rate > 0.1:
            rate = min(1.0, rate * 2)

        if stats.avg_duration_ms > self._sampling.slow_threshold_ms / 2:
            rate = min(1.0, rate * 1.5)

        rate = max(self._sampling.min_sample_rate,
                   min(self._sampling.max_sample_rate, rate))
        return rate

    def _should_sample(self, rate: float, ctx: SpanContext) -> bool:
        """Deterministic sampling based on trace ID."""
        hash_input = f"{ctx.trace_id}:{rate}"
        hash_value = int(hashlib.md5(hash_input.encode()).hexdigest()[:8], 16)
        threshold = int(rate * 0xFFFFFFFF)
        return hash_value < threshold

    def _update_stats(self, pattern_key: str, ctx: SpanContext, kept: bool):
        """Update pattern statistics. Safe to call under pattern_lock (RLock)."""
        with self.pattern_lock:
            stats = self.pattern_stats[pattern_key]
            now = time.time()

            if stats.count == 0:
                stats.first_seen = now

            stats.last_seen = now
            stats.count += 1
            stats.total_duration_ms += ctx.duration_ms

            if ctx.status_code in self._sampling.error_codes:
                stats.error_count += 1

            if kept:
                stats.sample_kept += 1
            else:
                stats.sample_dropped += 1

    def decide(self, ctx: SpanContext) -> Tuple[Decision, str, float]:
        """
        Make a smart decision about what to do with this span.

        Returns: (decision, reason, effective_sample_rate)

        Thread-safe. The summarize tier holds pattern_lock while reading stats
        and then calls _update_stats which re-acquires it - this is safe because
        pattern_lock is an RLock.
        """
        pattern_key = self._get_pattern_key(ctx)

        # TIER 1: True garbage - always drop
        if self._is_garbage(ctx):
            self.decisions[Decision.DROP] += 1
            self._update_stats(pattern_key, ctx, kept=False)
            return Decision.DROP, "garbage_pattern", 0.0

        # TIER 2: Errors - ALWAYS pass
        if self._is_error(ctx):
            self.decisions[Decision.PASS] += 1
            self._update_stats(pattern_key, ctx, kept=True)
            self._mark_trace_important(ctx.trace_id)
            return Decision.PASS, "error_protection", 1.0

        # TIER 3: Slow requests - always pass
        if self._is_slow(ctx):
            self.decisions[Decision.PASS] += 1
            self._update_stats(pattern_key, ctx, kept=True)
            self._mark_trace_important(ctx.trace_id)
            return Decision.PASS, "slow_request", 1.0

        # TIER 4: Trace context preservation
        if self._is_trace_important(ctx.trace_id):
            self.decisions[Decision.PASS] += 1
            self._update_stats(pattern_key, ctx, kept=True)
            return Decision.PASS, "trace_context", 1.0

        # TIER 5: First occurrence - always keep
        if self._sampling.always_keep_first and self._is_first_occurrence(pattern_key):
            self.decisions[Decision.PASS] += 1
            self._update_stats(pattern_key, ctx, kept=True)
            if ctx.is_root:
                self._mark_trace_important(ctx.trace_id)
            return Decision.PASS, "first_occurrence", 1.0

        # TIER 6: High-volume reduction (SUMMARIZE)
        # Uses RLock so _update_stats can re-acquire pattern_lock safely
        with self.pattern_lock:
            stats = self.pattern_stats[pattern_key]
            if stats.count > self._sampling.summarize_after_count:
                rate = self._sampling.summary_sample_rate
                if self._should_sample(rate, ctx):
                    self.decisions[Decision.SUMMARIZE] += 1
                    self._update_stats(pattern_key, ctx, kept=True)
                    return Decision.SUMMARIZE, f"high_volume_sample_{stats.count}", rate
                else:
                    self.decisions[Decision.DROP] += 1
                    self._update_stats(pattern_key, ctx, kept=False)
                    return Decision.DROP, f"high_volume_skip_{stats.count}", rate

        # TIER 7: LLM-assisted (if enabled)
        if self.llm_layer:
            from telemetrybouncer.llm import LLMDecision
            llm_decision, llm_rate, llm_source = self.llm_layer.decide(
                pattern_key,
                {"pattern": pattern_key, "example": f"{ctx.service}:{ctx.name}"}
            )
            if llm_decision == LLMDecision.ALLOW:
                self.decisions[Decision.PASS] += 1
                self._update_stats(pattern_key, ctx, kept=True)
                return Decision.PASS, f"llm:{llm_source}", 1.0
            elif llm_decision == LLMDecision.DROP:
                self.decisions[Decision.DROP] += 1
                self._update_stats(pattern_key, ctx, kept=False)
                return Decision.DROP, f"llm:{llm_source}", 0.0
            else:
                rate = llm_rate
                if self._should_sample(rate, ctx):
                    self.decisions[Decision.SAMPLE] += 1
                    self._update_stats(pattern_key, ctx, kept=True)
                    return Decision.SAMPLE, f"llm:{llm_source}@{rate:.2%}", rate
                else:
                    self.decisions[Decision.DROP] += 1
                    self._update_stats(pattern_key, ctx, kept=False)
                    return Decision.DROP, f"llm_skip:{llm_source}@{rate:.2%}", rate

        # TIER 8: Adaptive sampling (fallback)
        rate = self._calculate_sample_rate(pattern_key, ctx)
        if self._should_sample(rate, ctx):
            self.decisions[Decision.SAMPLE] += 1
            self._update_stats(pattern_key, ctx, kept=True)
            if ctx.is_root:
                self._mark_trace_important(ctx.trace_id)
            return Decision.SAMPLE, f"sampled@{rate:.2%}", rate
        else:
            self.decisions[Decision.DROP] += 1
            self._update_stats(pattern_key, ctx, kept=False)
            return Decision.DROP, f"sample_skip@{rate:.2%}", rate

    def get_stats(self) -> Dict:
        """Get bouncer statistics."""
        total = sum(self.decisions.values())

        kept = 0
        dropped = 0
        with self.pattern_lock:
            for stats in self.pattern_stats.values():
                kept += stats.sample_kept
                dropped += stats.sample_dropped

        result = {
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

        if self.llm_layer:
            result["llm"] = self.llm_layer.stats()

        return result

    def _get_top_patterns(self, n: int) -> List[Dict]:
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
