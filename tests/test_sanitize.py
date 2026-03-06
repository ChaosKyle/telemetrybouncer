"""Tests for the PII sanitizer."""

from telemetrybouncer.sanitize import sanitize


class TestSanitize:
    def test_ip_addresses_redacted(self):
        result = sanitize("Request from 192.168.1.100")
        assert "[IP]" in result
        assert "192.168.1.100" not in result

    def test_email_addresses_redacted(self):
        result = sanitize("Contact admin@example.com for help")
        assert "[EMAIL]" in result
        assert "admin@example.com" not in result

    def test_long_numbers_redacted(self):
        result = sanitize("User 1234567890 logged in")
        assert "[NUM]" in result
        assert "1234567890" not in result

    def test_api_keys_redacted(self):
        result = sanitize("api_key=sk_live_abcdef123456789xyz")
        assert "[SECRET]" in result
        assert "sk_live_abcdef123456789xyz" not in result

    def test_short_numbers_preserved(self):
        result = sanitize("Error code 404")
        assert "404" in result

    def test_normal_text_preserved(self):
        result = sanitize("GET /api/users 200 OK")
        assert "GET" in result
        assert "200" in result
        assert "OK" in result
