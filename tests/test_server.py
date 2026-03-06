"""Tests for the server dashboard and stats API."""

import json

import pytest

from telemetrybouncer.config import BouncerConfig
from telemetrybouncer.engine import SmartBouncer, SpanContext
from telemetrybouncer.server import create_app


@pytest.fixture
def bouncer():
    return SmartBouncer(BouncerConfig())


@pytest.fixture
def client(bouncer):
    app = create_app(bouncer)
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client, bouncer


class TestDashboard:
    def test_dashboard_serves_html(self, client):
        c, _ = client
        resp = c.get("/")
        assert resp.status_code == 200
        assert b"TELEMETRY BOUNCER" in resp.data
        assert b"/api/stats" in resp.data

    def test_dashboard_has_correct_field_ids(self, client):
        c, _ = client
        resp = c.get("/")
        html = resp.data.decode()
        # These IDs must match what the JS fetches from /api/stats
        assert 'id="total"' in html
        assert 'id="kept"' in html
        assert 'id="reduced"' in html
        assert 'id="pass"' in html
        assert 'id="sample"' in html
        assert 'id="summarize"' in html
        assert 'id="drop"' in html


class TestStatsAPI:
    def test_stats_returns_json(self, client):
        c, _ = client
        resp = c.get("/api/stats")
        assert resp.status_code == 200
        data = json.loads(resp.data)
        assert "total_processed" in data
        assert "actual" in data
        assert "decisions" in data
        assert "top_patterns" in data

    def test_stats_contract_matches_dashboard(self, client):
        """The stats API contract must match what the dashboard JS expects."""
        c, bouncer = client

        # Generate some data
        from telemetrybouncer.engine import Decision
        bouncer.decide(SpanContext("t1", "s1", None, "health", "api", 5, 200, {}, True))
        bouncer.decide(SpanContext("t2", "s2", None, "GET /error", "api", 50, 500, {}, True))

        resp = c.get("/api/stats")
        data = json.loads(resp.data)

        # Dashboard expects these exact fields
        assert isinstance(data["total_processed"], int)
        assert isinstance(data["actual"]["kept"], int)
        assert isinstance(data["actual"]["dropped"], int)
        assert isinstance(data["actual"]["effective_rate"], float)
        assert isinstance(data["reduction_percent"], (int, float))
        assert isinstance(data["decisions"]["PASS"], int)
        assert isinstance(data["decisions"]["SAMPLE"], int)
        assert isinstance(data["decisions"]["SUMMARIZE"], int)
        assert isinstance(data["decisions"]["DROP"], int)
        assert isinstance(data["top_patterns"], list)

    def test_stats_kept_plus_dropped_equals_total(self, client):
        c, bouncer = client
        for i in range(10):
            bouncer.decide(SpanContext(
                f"t{i}", f"s{i}", None, "GET /api/test", "svc", 50, 200, {}, True
            ))

        resp = c.get("/api/stats")
        data = json.loads(resp.data)
        assert data["actual"]["kept"] + data["actual"]["dropped"] == data["total_processed"]


class TestHealthEndpoint:
    def test_health_returns_status(self, client):
        c, _ = client
        resp = c.get("/health")
        assert resp.status_code == 200
        data = json.loads(resp.data)
        assert data["status"] == "healthy"
        assert "uptime_seconds" in data
        assert "effective_rate" in data
