"""Tests for the SmartBouncer decision engine."""

import threading
import time

import pytest

from telemetrybouncer.config import BouncerConfig, SamplingConfig
from telemetrybouncer.engine import Decision, SmartBouncer, SpanContext


def make_span(
    name="GET /api/test",
    service="test-svc",
    status_code=200,
    duration_ms=50.0,
    trace_id="t1",
    span_id="s1",
    parent_span_id=None,
    attributes=None,
    is_root=True,
):
    return SpanContext(
        trace_id=trace_id,
        span_id=span_id,
        parent_span_id=parent_span_id,
        name=name,
        service=service,
        duration_ms=duration_ms,
        status_code=status_code,
        attributes=attributes or {},
        is_root=is_root,
    )


class TestDropDecisions:
    def test_health_check_dropped(self):
        bouncer = SmartBouncer()
        ctx = make_span(name="health", service="api")
        decision, reason, rate = bouncer.decide(ctx)
        assert decision == Decision.DROP
        assert reason == "garbage_pattern"

    def test_readiness_probe_dropped(self):
        bouncer = SmartBouncer()
        ctx = make_span(name="readiness check", service="api")
        decision, _, _ = bouncer.decide(ctx)
        assert decision == Decision.DROP

    def test_kube_probe_dropped(self):
        bouncer = SmartBouncer()
        ctx = make_span(name="GET /healthz kube-probe", service="api")
        decision, _, _ = bouncer.decide(ctx)
        assert decision == Decision.DROP

    def test_options_request_dropped(self):
        bouncer = SmartBouncer()
        ctx = make_span(name="OPTIONS /api/users", service="api")
        decision, _, _ = bouncer.decide(ctx)
        assert decision == Decision.DROP

    def test_favicon_dropped(self):
        bouncer = SmartBouncer()
        ctx = make_span(name="GET /favicon.ico", service="web")
        decision, _, _ = bouncer.decide(ctx)
        assert decision == Decision.DROP


class TestPassDecisions:
    def test_error_status_always_passed(self):
        bouncer = SmartBouncer()
        ctx = make_span(name="GET /api/users", status_code=500)
        decision, reason, rate = bouncer.decide(ctx)
        assert decision == Decision.PASS
        assert reason == "error_protection"
        assert rate == 1.0

    def test_error_in_name_always_passed(self):
        bouncer = SmartBouncer()
        ctx = make_span(name="error handling something", status_code=200)
        decision, _, _ = bouncer.decide(ctx)
        assert decision == Decision.PASS

    def test_slow_request_always_passed(self):
        bouncer = SmartBouncer()
        ctx = make_span(name="GET /api/slow", duration_ms=2000)
        decision, reason, _ = bouncer.decide(ctx)
        assert decision == Decision.PASS
        assert reason == "slow_request"

    def test_first_occurrence_passed(self):
        bouncer = SmartBouncer()
        ctx = make_span(name="GET /api/new-endpoint", trace_id="t100", span_id="s100")
        decision, reason, _ = bouncer.decide(ctx)
        assert decision == Decision.PASS
        assert reason == "first_occurrence"

    def test_trace_context_preserved(self):
        bouncer = SmartBouncer()
        # First: error span marks trace as important
        error_ctx = make_span(
            name="POST /api/order", status_code=500,
            trace_id="important-trace", span_id="s1", is_root=True,
        )
        bouncer.decide(error_ctx)

        # Then: child span in same trace should pass
        child_ctx = make_span(
            name="SELECT orders", service="db",
            trace_id="important-trace", span_id="s2",
            parent_span_id="s1", is_root=False,
        )
        decision, reason, _ = bouncer.decide(child_ctx)
        assert decision == Decision.PASS
        assert reason == "trace_context"


class TestSampleDecisions:
    def test_normal_span_sampled_after_first(self):
        bouncer = SmartBouncer()
        # First occurrence passes
        ctx1 = make_span(name="GET /api/items", trace_id="t1", span_id="s1")
        d1, _, _ = bouncer.decide(ctx1)
        assert d1 == Decision.PASS

        # Subsequent ones get sampled (SAMPLE or DROP depending on hash)
        decisions = set()
        for i in range(50):
            ctx = make_span(
                name="GET /api/items", trace_id=f"t{i+100}", span_id=f"s{i+100}"
            )
            d, _, _ = bouncer.decide(ctx)
            decisions.add(d)

        # Should see some SAMPLE and some DROP
        assert Decision.SAMPLE in decisions or Decision.DROP in decisions


class TestSummarizePath:
    """Tests for the high-volume summarize tier, including deadlock regression."""

    def test_summarize_tier_reached_for_high_volume(self):
        config = BouncerConfig()
        config.sampling.summarize_after_count = 10
        bouncer = SmartBouncer(config)

        # Feed enough identical spans to trigger summarize
        for i in range(20):
            ctx = make_span(
                name="GET /api/products", service="catalog",
                trace_id=f"t{i}", span_id=f"s{i}",
            )
            bouncer.decide(ctx)

        stats = bouncer.get_stats()
        # After 10+ of the same pattern, should see SUMMARIZE or DROP decisions
        total = stats["decisions"]["SUMMARIZE"] + stats["decisions"]["DROP"]
        assert total > 0

    def test_summarize_path_does_not_deadlock(self):
        """
        Regression test for the deadlock bug.

        The original code used threading.Lock() for pattern_lock. The summarize
        tier (Tier 6) acquires pattern_lock, then calls _update_stats() which
        also acquires pattern_lock. With Lock() this deadlocks. With RLock()
        it works correctly.

        This test verifies the fix by hammering the summarize path from multiple
        threads with a timeout - if it deadlocks, the test fails.
        """
        config = BouncerConfig()
        config.sampling.summarize_after_count = 5
        bouncer = SmartBouncer(config)

        # Pre-populate pattern to reach summarize threshold
        for i in range(10):
            ctx = make_span(
                name="GET /api/products", service="catalog",
                trace_id=f"seed-{i}", span_id=f"seed-{i}",
            )
            bouncer.decide(ctx)

        # Now hammer from multiple threads - this would deadlock with Lock()
        errors = []
        completed = threading.Event()

        def worker(thread_id):
            try:
                for i in range(100):
                    ctx = make_span(
                        name="GET /api/products", service="catalog",
                        trace_id=f"t{thread_id}-{i}", span_id=f"s{thread_id}-{i}",
                    )
                    bouncer.decide(ctx)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=worker, args=(tid,)) for tid in range(8)]
        for t in threads:
            t.start()

        # Wait with timeout - deadlock would cause this to fail
        for t in threads:
            t.join(timeout=10)
            if t.is_alive():
                pytest.fail(
                    "Thread still alive after 10s - likely DEADLOCKED in summarize path. "
                    "This is the original bug: pattern_lock must be RLock, not Lock."
                )

        assert not errors, f"Worker threads raised errors: {errors}"

        # Verify stats are consistent
        stats = bouncer.get_stats()
        assert stats["total_processed"] > 0
        kept = stats["actual"]["kept"]
        dropped = stats["actual"]["dropped"]
        assert kept + dropped == stats["total_processed"]

    def test_summarize_concurrent_stats_consistency(self):
        """Verify stats remain consistent under concurrent summarize decisions."""
        config = BouncerConfig()
        config.sampling.summarize_after_count = 3
        bouncer = SmartBouncer(config)

        def worker(pattern_suffix, count):
            for i in range(count):
                ctx = make_span(
                    name=f"GET /api/endpoint{pattern_suffix}",
                    service="svc",
                    trace_id=f"t-{pattern_suffix}-{i}",
                    span_id=f"s-{pattern_suffix}-{i}",
                )
                bouncer.decide(ctx)

        threads = [
            threading.Thread(target=worker, args=(p, 50))
            for p in range(10)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        stats = bouncer.get_stats()
        kept = stats["actual"]["kept"]
        dropped = stats["actual"]["dropped"]
        assert kept + dropped == stats["total_processed"]
        assert stats["total_processed"] == 500  # 10 patterns * 50 each


class TestStats:
    def test_initial_stats(self):
        bouncer = SmartBouncer()
        stats = bouncer.get_stats()
        assert stats["total_processed"] == 0
        assert stats["actual"]["kept"] == 0
        assert stats["actual"]["dropped"] == 0
        assert stats["reduction_percent"] == 0

    def test_stats_after_decisions(self):
        bouncer = SmartBouncer()

        # Drop a health check
        bouncer.decide(make_span(name="health", trace_id="t1", span_id="s1"))
        # Pass an error
        bouncer.decide(make_span(name="GET /api", status_code=500, trace_id="t2", span_id="s2"))

        stats = bouncer.get_stats()
        assert stats["total_processed"] == 2
        assert stats["actual"]["kept"] >= 1  # At least the error
        assert stats["actual"]["dropped"] >= 1  # At least the health check

    def test_top_patterns_populated(self):
        bouncer = SmartBouncer()
        for i in range(5):
            bouncer.decide(make_span(
                name="GET /api/users", trace_id=f"t{i}", span_id=f"s{i}"
            ))

        stats = bouncer.get_stats()
        assert len(stats["top_patterns"]) > 0
        assert stats["top_patterns"][0]["pattern"] == "test-svc:GET /api/users"


class TestPatternNormalization:
    def test_numeric_ids_normalized(self):
        bouncer = SmartBouncer()
        ctx = make_span(name="GET /users/12345/orders/67890")
        key = bouncer._get_pattern_key(ctx)
        assert "{id}" in key
        assert "12345" not in key

    def test_uuids_normalized(self):
        bouncer = SmartBouncer()
        ctx = make_span(name="GET /items/550e8400-e29b-41d4-a716-446655440000")
        key = bouncer._get_pattern_key(ctx)
        assert "{uuid}" in key

    def test_hex_strings_normalized(self):
        bouncer = SmartBouncer()
        ctx = make_span(name="GET /traces/abcdef1234567890abcdef")
        key = bouncer._get_pattern_key(ctx)
        assert "{hex}" in key
