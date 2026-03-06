"""
LLM Decision Layer - Async, Cached, Non-Blocking.

The hot path NEVER waits for LLM:
1. All decisions come from cache (microseconds)
2. Unknown patterns get default decision instantly
3. Unknown patterns queued for async LLM batch processing
4. LLM responses update cache for future spans
"""

import hashlib
import queue
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

from telemetrybouncer.config import LLMConfig
from telemetrybouncer.sanitize import sanitize


class LLMDecision(Enum):
    ALLOW = "ALLOW"
    SAMPLE = "SAMPLE"
    SUMMARIZE = "SUMMARIZE"
    DROP = "DROP"


@dataclass
class PatternDecision:
    decision: LLMDecision
    confidence: float
    reason: str
    sample_rate: float
    timestamp: float = field(default_factory=time.time)
    source: str = "default"
    ttl_seconds: int = 3600

    def is_expired(self) -> bool:
        return time.time() - self.timestamp > self.ttl_seconds


class DecisionCache:
    """Thread-safe LRU cache for pattern decisions."""

    def __init__(self, max_size: int = 100000):
        self.max_size = max_size
        self.cache: Dict[str, PatternDecision] = {}
        self.access_order: Dict[str, float] = {}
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
                    del self.cache[pattern_key]
                    del self.access_order[pattern_key]
            self.misses += 1
            return None

    def put(self, pattern_key: str, decision: PatternDecision):
        with self.lock:
            if len(self.cache) >= self.max_size and pattern_key not in self.cache:
                self._evict_lru()
            self.cache[pattern_key] = decision
            self.access_order[pattern_key] = time.time()

    def _evict_lru(self):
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
    """Batches patterns for async LLM inference. Non-blocking."""

    def __init__(self, config: LLMConfig, cache: DecisionCache):
        self.config = config
        self.cache = cache
        self.queue: queue.Queue = queue.Queue(maxsize=config.max_queue_size)
        self.pending: Dict[str, dict] = {}
        self.lock = threading.Lock()

        self.batches_sent = 0
        self.patterns_processed = 0
        self.llm_errors = 0

        self.running = True
        self.batch_thread = threading.Thread(target=self._batch_loop, daemon=True)
        self.batch_thread.start()

    def queue_pattern(self, pattern_key: str, example_data: dict):
        with self.lock:
            if pattern_key in self.pending:
                return
            if self.queue.full():
                try:
                    old_key = self.queue.get_nowait()
                    self.pending.pop(old_key, None)
                except queue.Empty:
                    pass
            self.pending[pattern_key] = example_data
            try:
                self.queue.put_nowait(pattern_key)
            except queue.Full:
                pass

    def _batch_loop(self):
        batch = []
        last_flush = time.time()
        batch_interval_sec = self.config.batch_size / 1000 if hasattr(self.config, 'batch_size') else 1.0

        while self.running:
            try:
                pattern_key = self.queue.get(timeout=0.1)
                with self.lock:
                    if pattern_key in self.pending:
                        batch.append((pattern_key, self.pending[pattern_key]))

                should_flush = (
                    len(batch) >= self.config.batch_size or
                    (batch and time.time() - last_flush > 1.0)
                )
                if should_flush:
                    self._process_batch(batch)
                    batch = []
                    last_flush = time.time()

            except queue.Empty:
                if batch and time.time() - last_flush > 1.0:
                    self._process_batch(batch)
                    batch = []
                    last_flush = time.time()

    def _process_batch(self, batch: List[Tuple[str, dict]]):
        if not batch or not self.config.endpoint:
            for pattern_key, _ in batch:
                self._apply_default(pattern_key)
            return

        self.batches_sent += 1
        patterns_text = "\n".join(
            f"{i+1}. {data.get('pattern', pk)}: {data.get('example', '')[:200]}"
            for i, (pk, data) in enumerate(batch)
        )

        prompt = f"""Analyze these telemetry patterns and decide their value for debugging/monitoring.

For each pattern, respond with: PATTERN_NUMBER|DECISION|SAMPLE_RATE|REASON

Decisions:
- ALLOW: High debugging value, keep 100%
- SAMPLE: Medium value, keep the given sample rate (0.01-0.5)
- DROP: Zero value (health checks, static assets)

Patterns:
{patterns_text}

Respond with one line per pattern, nothing else."""

        try:
            response = self._call_llm(prompt)
            decisions = self._parse_response(response, batch)
            for pattern_key, decision in decisions.items():
                self.cache.put(pattern_key, decision)
                self.patterns_processed += 1
                with self.lock:
                    self.pending.pop(pattern_key, None)
        except Exception as e:
            self.llm_errors += 1
            for pattern_key, _ in batch:
                self._apply_default(pattern_key)

    def _call_llm(self, prompt: str) -> str:
        endpoint = self.config.endpoint
        timeout = self.config.timeout_ms / 1000

        if "/api/generate" in endpoint:
            response = requests.post(
                endpoint,
                json={"model": self.config.model, "prompt": prompt, "stream": False},
                timeout=timeout,
            )
            return response.json().get("response", "")
        elif "/v1/chat" in endpoint:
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
            response = requests.post(
                endpoint,
                json={"prompt": prompt, "model": self.config.model},
                timeout=timeout,
            )
            return response.text

    def _parse_response(self, response: str, batch: List[Tuple[str, dict]]) -> Dict[str, PatternDecision]:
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
                            decision=decision, confidence=0.8, reason=reason,
                            sample_rate=min(1.0, max(0.01, sample_rate)),
                            source="llm", ttl_seconds=self.config.cache_ttl_seconds,
                        )
            except (ValueError, IndexError, KeyError):
                continue

        for pattern_key, _ in batch:
            if pattern_key not in decisions:
                decisions[pattern_key] = self._make_default()
        return decisions

    def _apply_default(self, pattern_key: str):
        self.cache.put(pattern_key, self._make_default())
        with self.lock:
            self.pending.pop(pattern_key, None)

    def _make_default(self) -> PatternDecision:
        return PatternDecision(
            decision=LLMDecision.SAMPLE, confidence=0.5, reason="default",
            sample_rate=0.1, source="default",
            ttl_seconds=self.config.cache_ttl_seconds,
        )

    def stats(self) -> Dict:
        return {
            "queue_size": self.queue.qsize(),
            "pending_patterns": len(self.pending),
            "batches_sent": self.batches_sent,
            "patterns_processed": self.patterns_processed,
            "llm_errors": self.llm_errors,
        }

    def shutdown(self):
        self.running = False
        self.batch_thread.join(timeout=5)


class LLMDecisionLayer:
    """
    Main interface for LLM-assisted decisions.

    Guarantees:
    - Hot path latency < 100us (cache lookup only)
    - Never blocks on LLM
    - Graceful degradation if LLM down
    """

    def __init__(self, config: Optional[LLMConfig] = None):
        self.config = config or LLMConfig()
        self.cache = DecisionCache(self.config.cache_max_size)
        self.batcher = LLMBatcher(self.config, self.cache)
        self._init_rule_cache()

        self.total_decisions = 0
        self.cache_decisions = 0
        self.default_decisions = 0

    def _init_rule_cache(self):
        garbage = ["health", "healthz", "ready", "readiness", "liveness",
                    "kube-probe", "favicon", "OPTIONS", "grpc.health"]
        for pattern in garbage:
            self.cache.put(f"rule:{pattern}", PatternDecision(
                decision=LLMDecision.DROP, confidence=1.0, reason="garbage_pattern",
                sample_rate=0.0, source="rule", ttl_seconds=86400 * 365,
            ))
        vip = ["error", "exception", "panic", "fatal", "crash",
               "timeout", "failed", "failure", "500", "502", "503"]
        for pattern in vip:
            self.cache.put(f"rule:{pattern}", PatternDecision(
                decision=LLMDecision.ALLOW, confidence=1.0, reason="vip_pattern",
                sample_rate=1.0, source="rule", ttl_seconds=86400 * 365,
            ))

    def decide(self, pattern_key: str, example_data: Optional[dict] = None) -> Tuple[LLMDecision, float, str]:
        self.total_decisions += 1

        cached = self.cache.get(pattern_key)
        if cached:
            self.cache_decisions += 1
            return cached.decision, cached.sample_rate, f"cache:{cached.source}"

        for rule_key in ["error", "exception", "panic", "fatal", "health", "ready", "favicon"]:
            if rule_key in pattern_key.lower():
                rule_cached = self.cache.get(f"rule:{rule_key}")
                if rule_cached:
                    self.cache_decisions += 1
                    return rule_cached.decision, rule_cached.sample_rate, f"rule:{rule_key}"

        self.default_decisions += 1
        if example_data:
            self.batcher.queue_pattern(pattern_key, example_data)

        return LLMDecision.SAMPLE, 0.1, "default"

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
