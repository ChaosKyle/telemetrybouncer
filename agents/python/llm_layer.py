#!/usr/bin/env python3
"""
LLM Decision Layer - Async, Cached, Non-Blocking

The hot path NEVER waits for LLM. Here's how:

1. All decisions come from cache (microseconds)
2. Unknown patterns get default decision instantly
3. Unknown patterns queued for async LLM batch processing
4. LLM responses update cache for future spans
5. Strict latency budget - fallback if LLM slow/down

Flow:
  span arrives
      ↓
  check cache (< 1μs)
      ↓
  HIT → return cached decision
  MISS → return default, queue for LLM
      ↓
  [async] batch LLM inference
      ↓
  update cache with LLM decision
      ↓
  future spans with same pattern = instant

This means first occurrence of new pattern uses default (SAMPLE),
but ALL subsequent spans get LLM-informed decision from cache.
"""

import asyncio
import hashlib
import json
import os
import queue
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor

import requests
import yaml

from sanitize import sanitize


class LLMDecision(Enum):
    ALLOW = "ALLOW"       # High value, keep it
    SAMPLE = "SAMPLE"     # Medium value, sample it
    SUMMARIZE = "SUMMARIZE"  # Low value, collapse
    DROP = "DROP"         # No value, drop it


@dataclass
class PatternDecision:
    """Cached decision for a pattern."""
    decision: LLMDecision
    confidence: float
    reason: str
    sample_rate: float
    timestamp: float = field(default_factory=time.time)
    source: str = "default"  # "default", "rule", "llm", "learned"
    ttl_seconds: int = 3600  # 1 hour default TTL

    def is_expired(self) -> bool:
        return time.time() - self.timestamp > self.ttl_seconds


@dataclass
class LLMConfig:
    """LLM layer configuration."""
    # Endpoint
    endpoint: str = ""
    model: str = "llama3"
    api_key: str = ""

    # Latency budget (STRICT)
    timeout_ms: int = 5000          # Max 5s for LLM call
    hot_path_budget_us: int = 100   # Max 100μs for hot path decision

    # Batching
    batch_size: int = 50            # Batch this many patterns
    batch_interval_ms: int = 1000   # Or flush every 1s
    max_queue_size: int = 10000     # Max pending patterns

    # Cache
    cache_ttl_seconds: int = 3600   # 1 hour cache TTL
    cache_max_size: int = 100000    # Max patterns in cache

    # Defaults for unknown patterns (used while waiting for LLM)
    default_decision: LLMDecision = LLMDecision.SAMPLE
    default_sample_rate: float = 0.1  # 10% until LLM decides

    # Fallback when LLM unavailable
    fallback_enabled: bool = True
    fallback_decision: LLMDecision = LLMDecision.SAMPLE
    fallback_sample_rate: float = 0.1


class DecisionCache:
    """
    Thread-safe LRU cache for pattern decisions.
    O(1) lookup, bounded memory.
    """

    def __init__(self, max_size: int = 100000):
        self.max_size = max_size
        self.cache: Dict[str, PatternDecision] = {}
        self.access_order: Dict[str, float] = {}  # For LRU
        self.lock = threading.RLock()
        self.hits = 0
        self.misses = 0

    def get(self, pattern_key: str) -> Optional[PatternDecision]:
        with self.lock:
            if pattern_key in self.cache:
                decision = self.cache[pattern_key]
                if not decision.is_expired():
                    self.access_order[pattern_key] = time.time()
                    self.hits += 1
                    return decision
                else:
                    # Expired, remove it
                    del self.cache[pattern_key]
                    del self.access_order[pattern_key]

            self.misses += 1
            return None

    def put(self, pattern_key: str, decision: PatternDecision):
        with self.lock:
            # Evict if at capacity
            if len(self.cache) >= self.max_size and pattern_key not in self.cache:
                self._evict_lru()

            self.cache[pattern_key] = decision
            self.access_order[pattern_key] = time.time()

    def _evict_lru(self):
        """Evict least recently used entry."""
        if not self.access_order:
            return

        oldest_key = min(self.access_order, key=self.access_order.get)
        del self.cache[oldest_key]
        del self.access_order[oldest_key]

    def stats(self) -> Dict:
        with self.lock:
            total = self.hits + self.misses
            return {
                "size": len(self.cache),
                "max_size": self.max_size,
                "hits": self.hits,
                "misses": self.misses,
                "hit_rate": self.hits / total if total > 0 else 0,
            }


class LLMBatcher:
    """
    Batches patterns for async LLM inference.
    Non-blocking. Fire and forget.
    """

    def __init__(
        self,
        config: LLMConfig,
        cache: DecisionCache,
        on_decision: Optional[Callable[[str, PatternDecision], None]] = None,
    ):
        self.config = config
        self.cache = cache
        self.on_decision = on_decision

        self.queue: queue.Queue = queue.Queue(maxsize=config.max_queue_size)
        self.pending: Dict[str, dict] = {}  # pattern_key -> example data
        self.lock = threading.Lock()

        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="llm-")
        self.running = True

        # Stats
        self.batches_sent = 0
        self.patterns_processed = 0
        self.llm_errors = 0
        self.llm_timeouts = 0

        # Start batch processor
        self.batch_thread = threading.Thread(target=self._batch_loop, daemon=True)
        self.batch_thread.start()

    def queue_pattern(self, pattern_key: str, example_data: dict):
        """Queue a pattern for LLM decision. Non-blocking."""
        with self.lock:
            if pattern_key in self.pending:
                return  # Already queued

            if self.queue.full():
                # Drop oldest to make room
                try:
                    old_key = self.queue.get_nowait()
                    self.pending.pop(old_key, None)
                except queue.Empty:
                    pass

            self.pending[pattern_key] = example_data

            try:
                self.queue.put_nowait(pattern_key)
            except queue.Full:
                pass  # Best effort

    def _batch_loop(self):
        """Background loop that batches and sends to LLM."""
        batch = []
        last_flush = time.time()

        while self.running:
            try:
                # Try to get from queue with timeout
                pattern_key = self.queue.get(timeout=0.1)
                with self.lock:
                    if pattern_key in self.pending:
                        batch.append((pattern_key, self.pending[pattern_key]))

                # Flush if batch full or interval elapsed
                should_flush = (
                    len(batch) >= self.config.batch_size or
                    (batch and time.time() - last_flush > self.config.batch_interval_ms / 1000)
                )

                if should_flush:
                    self._process_batch(batch)
                    batch = []
                    last_flush = time.time()

            except queue.Empty:
                # Flush partial batch on timeout
                if batch and time.time() - last_flush > self.config.batch_interval_ms / 1000:
                    self._process_batch(batch)
                    batch = []
                    last_flush = time.time()

    def _process_batch(self, batch: List[Tuple[str, dict]]):
        """Send batch to LLM and update cache."""
        if not batch or not self.config.endpoint:
            # No LLM configured, use defaults
            for pattern_key, _ in batch:
                self._apply_default(pattern_key)
            return

        self.batches_sent += 1

        # Build prompt
        patterns_text = "\n".join(
            f"{i+1}. {data.get('pattern', pattern_key)}: {data.get('example', '')[:200]}"
            for i, (pattern_key, data) in enumerate(batch)
        )

        prompt = f"""Analyze these telemetry patterns and decide their value for debugging/monitoring.

For each pattern, respond with: PATTERN_NUMBER|DECISION|SAMPLE_RATE|REASON

Decisions:
- ALLOW: High debugging value, keep 100%
- SAMPLE: Medium value, keep the given sample rate (0.01-0.5)
- SUMMARIZE: Low value but not garbage, collapse to 1%
- DROP: Zero value (health checks, static assets)

Patterns:
{patterns_text}

Respond with one line per pattern, nothing else."""

        try:
            # Call LLM
            response = self._call_llm(prompt)
            decisions = self._parse_response(response, batch)

            # Update cache
            for pattern_key, decision in decisions.items():
                self.cache.put(pattern_key, decision)
                self.patterns_processed += 1

                with self.lock:
                    self.pending.pop(pattern_key, None)

                if self.on_decision:
                    self.on_decision(pattern_key, decision)

        except Exception as e:
            print(f"[LLM] Batch error: {e}")
            self.llm_errors += 1

            # Apply defaults for failed batch
            for pattern_key, _ in batch:
                self._apply_default(pattern_key)

    def _call_llm(self, prompt: str) -> str:
        """Call LLM endpoint with timeout."""
        endpoint = self.config.endpoint
        timeout = self.config.timeout_ms / 1000

        # Detect endpoint type
        if "ollama" in endpoint or "/api/generate" in endpoint:
            # Ollama format
            response = requests.post(
                endpoint,
                json={
                    "model": self.config.model,
                    "prompt": prompt,
                    "stream": False,
                },
                timeout=timeout,
            )
            return response.json().get("response", "")

        elif "openai" in endpoint or "/v1/chat" in endpoint:
            # OpenAI format
            headers = {}
            if self.config.api_key:
                headers["Authorization"] = f"Bearer {self.config.api_key}"

            response = requests.post(
                endpoint,
                headers=headers,
                json={
                    "model": self.config.model,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 1000,
                },
                timeout=timeout,
            )
            return response.json()["choices"][0]["message"]["content"]

        else:
            # Generic POST
            response = requests.post(
                endpoint,
                json={"prompt": prompt, "model": self.config.model},
                timeout=timeout,
            )
            return response.text

    def _parse_response(
        self, response: str, batch: List[Tuple[str, dict]]
    ) -> Dict[str, PatternDecision]:
        """Parse LLM response into decisions."""
        decisions = {}

        for line in response.strip().split("\n"):
            try:
                parts = line.split("|")
                if len(parts) >= 3:
                    idx = int(parts[0].strip().rstrip(".")) - 1
                    if 0 <= idx < len(batch):
                        pattern_key = batch[idx][0]
                        decision_str = parts[1].strip().upper()
                        sample_rate = float(parts[2].strip())
                        reason = parts[3].strip() if len(parts) > 3 else "llm"

                        decision = LLMDecision[decision_str] if decision_str in LLMDecision.__members__ else LLMDecision.SAMPLE

                        decisions[pattern_key] = PatternDecision(
                            decision=decision,
                            confidence=0.8,
                            reason=reason,
                            sample_rate=min(1.0, max(0.01, sample_rate)),
                            source="llm",
                            ttl_seconds=self.config.cache_ttl_seconds,
                        )
            except (ValueError, IndexError, KeyError) as e:
                continue

        # Apply defaults for any patterns not in response
        for pattern_key, _ in batch:
            if pattern_key not in decisions:
                decisions[pattern_key] = self._make_default()

        return decisions

    def _apply_default(self, pattern_key: str):
        """Apply default decision for a pattern."""
        decision = self._make_default()
        self.cache.put(pattern_key, decision)
        with self.lock:
            self.pending.pop(pattern_key, None)

    def _make_default(self) -> PatternDecision:
        return PatternDecision(
            decision=self.config.default_decision,
            confidence=0.5,
            reason="default",
            sample_rate=self.config.default_sample_rate,
            source="default",
            ttl_seconds=self.config.cache_ttl_seconds,
        )

    def stats(self) -> Dict:
        return {
            "queue_size": self.queue.qsize(),
            "pending_patterns": len(self.pending),
            "batches_sent": self.batches_sent,
            "patterns_processed": self.patterns_processed,
            "llm_errors": self.llm_errors,
            "llm_timeouts": self.llm_timeouts,
        }

    def shutdown(self):
        self.running = False
        self.batch_thread.join(timeout=5)
        self.executor.shutdown(wait=False)


class LLMDecisionLayer:
    """
    Main interface for LLM-assisted decisions.

    GUARANTEES:
    - Hot path latency < 100μs (cache lookup only)
    - Never blocks on LLM
    - Graceful degradation if LLM down
    - Bounded memory usage
    """

    def __init__(self, config: Optional[LLMConfig] = None):
        self.config = config or LLMConfig()
        self.cache = DecisionCache(self.config.cache_max_size)
        self.batcher = LLMBatcher(self.config, self.cache)

        # Pre-populate cache with rule-based decisions
        self._init_rule_cache()

        # Stats
        self.total_decisions = 0
        self.cache_decisions = 0
        self.default_decisions = 0

    def _init_rule_cache(self):
        """Pre-populate cache with known patterns."""
        # Garbage patterns - always DROP
        garbage = [
            "health", "healthz", "ready", "readiness", "liveness",
            "kube-probe", "favicon", "OPTIONS", "grpc.health",
        ]
        for pattern in garbage:
            self.cache.put(f"rule:{pattern}", PatternDecision(
                decision=LLMDecision.DROP,
                confidence=1.0,
                reason="garbage_pattern",
                sample_rate=0.0,
                source="rule",
                ttl_seconds=86400 * 365,  # Never expires
            ))

        # VIP patterns - always ALLOW
        vip = [
            "error", "exception", "panic", "fatal", "crash",
            "timeout", "failed", "failure", "500", "502", "503",
        ]
        for pattern in vip:
            self.cache.put(f"rule:{pattern}", PatternDecision(
                decision=LLMDecision.ALLOW,
                confidence=1.0,
                reason="vip_pattern",
                sample_rate=1.0,
                source="rule",
                ttl_seconds=86400 * 365,
            ))

    def decide(
        self,
        pattern_key: str,
        example_data: Optional[dict] = None,
    ) -> Tuple[LLMDecision, float, str]:
        """
        Get decision for a pattern. NEVER BLOCKS.

        Returns: (decision, sample_rate, source)
        """
        self.total_decisions += 1
        start = time.perf_counter_ns()

        # 1. Check cache (fast path)
        cached = self.cache.get(pattern_key)
        if cached:
            self.cache_decisions += 1
            return cached.decision, cached.sample_rate, f"cache:{cached.source}"

        # 2. Check rule patterns
        for rule_key in ["error", "exception", "panic", "fatal", "health", "ready", "favicon"]:
            if rule_key in pattern_key.lower():
                rule_cached = self.cache.get(f"rule:{rule_key}")
                if rule_cached:
                    self.cache_decisions += 1
                    return rule_cached.decision, rule_cached.sample_rate, f"rule:{rule_key}"

        # 3. Cache miss - return default and queue for LLM
        self.default_decisions += 1

        # Queue for async LLM processing (non-blocking)
        if example_data:
            self.batcher.queue_pattern(pattern_key, example_data)

        # Return default immediately
        elapsed_us = (time.perf_counter_ns() - start) / 1000
        if elapsed_us > self.config.hot_path_budget_us:
            print(f"[WARN] Hot path exceeded budget: {elapsed_us:.1f}μs")

        return (
            self.config.default_decision,
            self.config.default_sample_rate,
            "default",
        )

    def stats(self) -> Dict:
        return {
            "total_decisions": self.total_decisions,
            "cache_decisions": self.cache_decisions,
            "default_decisions": self.default_decisions,
            "cache_hit_rate": self.cache_decisions / self.total_decisions if self.total_decisions > 0 else 0,
            "cache": self.cache.stats(),
            "batcher": self.batcher.stats(),
        }

    def shutdown(self):
        self.batcher.shutdown()


# ============================================
# Config loader
# ============================================
def load_llm_config(config_path: str = "bouncer.yaml") -> LLMConfig:
    """Load LLM config from YAML."""
    config = LLMConfig()

    try:
        with open(config_path) as f:
            data = yaml.safe_load(f)

        llm = data.get("llm", {})
        config.endpoint = llm.get("endpoint", "")
        config.model = llm.get("model", "llama3")
        config.api_key = llm.get("api_key", "")
        config.timeout_ms = llm.get("timeout_ms", 5000)

    except Exception as e:
        print(f"[WARN] Could not load LLM config: {e}")

    return config


# ============================================
# Demo
# ============================================
if __name__ == "__main__":
    print("=" * 60)
    print("  LLM DECISION LAYER - Async, Cached, Non-Blocking")
    print("=" * 60)
    print()
    print("  Guarantees:")
    print("    ✓ Hot path < 100μs (cache only)")
    print("    ✓ Never blocks on LLM")
    print("    ✓ Graceful degradation")
    print()

    # Create layer (no LLM endpoint = pure cache mode)
    layer = LLMDecisionLayer()

    # Simulate decisions
    patterns = [
        ("service:GET /health", {"example": "GET /health 200"}),
        ("service:GET /api/users/{id}", {"example": "GET /api/users/123 200"}),
        ("service:POST /api/orders", {"example": "POST /api/orders 500 error"}),
        ("service:GET /api/products", {"example": "GET /api/products 200"}),
    ]

    print("Making decisions (should be < 100μs each):\n")

    for pattern, data in patterns:
        start = time.perf_counter_ns()
        decision, rate, source = layer.decide(pattern, data)
        elapsed_us = (time.perf_counter_ns() - start) / 1000

        print(f"  {pattern}")
        print(f"    Decision: {decision.value}, Rate: {rate:.0%}, Source: {source}")
        print(f"    Latency: {elapsed_us:.1f}μs")
        print()

    # Simulate high volume
    print("Simulating 10,000 decisions...")
    start = time.perf_counter()
    for i in range(10000):
        layer.decide(f"service:GET /api/items/{i % 100}", {"example": f"item {i}"})
    elapsed = time.perf_counter() - start

    print(f"  Total: {elapsed*1000:.1f}ms")
    print(f"  Per decision: {elapsed*1000000/10000:.1f}μs")
    print()

    print("Stats:")
    stats = layer.stats()
    print(f"  Cache hit rate: {stats['cache_hit_rate']:.1%}")
    print(f"  Cache size: {stats['cache']['size']}")
    print(f"  Pending LLM: {stats['batcher']['pending_patterns']}")
    print()

    layer.shutdown()
