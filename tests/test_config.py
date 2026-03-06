"""Tests for configuration loading and validation."""

import os
import tempfile

import pytest
import yaml

from telemetrybouncer.config import (
    BouncerConfig,
    ConfigError,
    SamplingConfig,
    ServerConfig,
    load_config,
)


class TestDefaults:
    def test_default_config_has_sane_values(self):
        config = BouncerConfig()
        assert config.server.grpc_port == 4317
        assert config.server.dashboard_port == 9090
        assert config.sampling.base_sample_rate == 0.1
        assert config.sampling.min_sample_rate == 0.01
        assert config.sampling.error_sample_rate == 1.0
        assert config.llm.enabled is False
        assert config.sanitize.enabled is True

    def test_load_nonexistent_file_returns_defaults(self):
        config = load_config("/nonexistent/path/bouncer.yaml")
        assert config.server.grpc_port == 4317
        assert config.sampling.base_sample_rate == 0.1


class TestLoadValid:
    def test_load_minimal_config(self, tmp_path):
        cfg = tmp_path / "bouncer.yaml"
        cfg.write_text(yaml.dump({
            "server": {"grpc_port": 5317},
            "sampling": {"base_sample_rate": 0.2},
        }))
        config = load_config(str(cfg))
        assert config.server.grpc_port == 5317
        assert config.sampling.base_sample_rate == 0.2
        # Other values should be defaults
        assert config.sampling.min_sample_rate == 0.01

    def test_load_full_config(self, tmp_path):
        cfg = tmp_path / "bouncer.yaml"
        cfg.write_text(yaml.dump({
            "server": {
                "grpc_port": 5317,
                "dashboard_port": 8080,
                "upstream": "collector:4317",
                "workers": 20,
            },
            "sampling": {
                "base_sample_rate": 0.05,
                "min_sample_rate": 0.001,
                "max_sample_rate": 0.5,
                "error_sample_rate": 1.0,
                "error_codes": [500, 502],
                "slow_threshold_ms": 2000,
                "always_drop_patterns": ["^health"],
                "always_pass_patterns": ["error"],
            },
            "llm": {
                "endpoint": "http://localhost:11434/api/generate",
                "model": "llama3",
            },
            "sanitize": {"enabled": False},
        }))
        config = load_config(str(cfg))
        assert config.server.grpc_port == 5317
        assert config.server.workers == 20
        assert config.sampling.base_sample_rate == 0.05
        assert config.sampling.error_codes == [500, 502]
        assert config.llm.enabled is True  # auto-enabled when endpoint set
        assert config.sanitize.enabled is False

    def test_empty_file_returns_defaults(self, tmp_path):
        cfg = tmp_path / "bouncer.yaml"
        cfg.write_text("")
        config = load_config(str(cfg))
        assert config.server.grpc_port == 4317

    def test_int_coerced_to_float(self, tmp_path):
        cfg = tmp_path / "bouncer.yaml"
        cfg.write_text(yaml.dump({
            "sampling": {"base_sample_rate": 1},  # int, should become float
        }))
        config = load_config(str(cfg))
        assert config.sampling.base_sample_rate == 1.0
        assert isinstance(config.sampling.base_sample_rate, float)


class TestValidation:
    def test_unknown_top_level_key_raises(self, tmp_path):
        cfg = tmp_path / "bouncer.yaml"
        cfg.write_text(yaml.dump({"rules": {"aggressive": 8}}))
        with pytest.raises(ConfigError, match="Unknown config key.*rules"):
            load_config(str(cfg))

    def test_unknown_nested_key_raises(self, tmp_path):
        cfg = tmp_path / "bouncer.yaml"
        cfg.write_text(yaml.dump({
            "sampling": {"nonexistent_key": True},
        }))
        with pytest.raises(ConfigError, match="Unknown config key.*sampling.nonexistent_key"):
            load_config(str(cfg))

    def test_invalid_sample_rate_range(self, tmp_path):
        cfg = tmp_path / "bouncer.yaml"
        cfg.write_text(yaml.dump({
            "sampling": {"min_sample_rate": 0.5, "max_sample_rate": 0.1},
        }))
        with pytest.raises(ConfigError, match="Invalid sample rate range"):
            load_config(str(cfg))

    def test_negative_threshold(self, tmp_path):
        cfg = tmp_path / "bouncer.yaml"
        cfg.write_text(yaml.dump({
            "sampling": {"slow_threshold_ms": -1},
        }))
        with pytest.raises(ConfigError, match="slow_threshold_ms"):
            load_config(str(cfg))

    def test_invalid_port(self, tmp_path):
        cfg = tmp_path / "bouncer.yaml"
        cfg.write_text(yaml.dump({
            "server": {"grpc_port": 99999},
        }))
        with pytest.raises(ConfigError, match="grpc_port"):
            load_config(str(cfg))

    def test_base_rate_over_one(self, tmp_path):
        cfg = tmp_path / "bouncer.yaml"
        cfg.write_text(yaml.dump({
            "sampling": {"base_sample_rate": 1.5},
        }))
        with pytest.raises(ConfigError, match="base_sample_rate"):
            load_config(str(cfg))
