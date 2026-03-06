"""
Unified, validated configuration for Telemetry Bouncer.

One config model. One YAML schema. Fails fast on invalid or unknown keys.
"""

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml


# All valid top-level keys and their valid sub-keys
_VALID_SCHEMA = {
    "server": {"grpc_port", "dashboard_port", "upstream", "workers"},
    "sampling": {
        "base_sample_rate", "min_sample_rate", "max_sample_rate",
        "error_sample_rate", "error_codes",
        "slow_threshold_ms", "slow_sample_rate",
        "always_keep_first", "first_occurrence_window_sec",
        "preserve_trace_context", "root_span_boost",
        "high_volume_threshold", "volume_reduction_factor",
        "summarize_after_count", "summary_sample_rate",
        "always_drop_patterns", "always_pass_patterns",
    },
    "llm": {
        "enabled", "endpoint", "model", "api_key",
        "timeout_ms", "cache_ttl_seconds", "batch_size",
        "max_queue_size", "cache_max_size",
    },
    "sanitize": {"enabled"},
}


class ConfigError(Exception):
    """Raised when configuration is invalid."""


@dataclass
class ServerConfig:
    grpc_port: int = 4317
    dashboard_port: int = 9090
    upstream: str = "localhost:4317"
    workers: int = 10


@dataclass
class SamplingConfig:
    base_sample_rate: float = 0.1
    min_sample_rate: float = 0.01
    max_sample_rate: float = 1.0

    error_sample_rate: float = 1.0
    error_codes: List[int] = field(default_factory=lambda: [500, 501, 502, 503, 504])

    slow_threshold_ms: float = 1000.0
    slow_sample_rate: float = 1.0

    always_keep_first: bool = True
    first_occurrence_window_sec: int = 300

    preserve_trace_context: bool = True
    root_span_boost: float = 2.0

    high_volume_threshold: int = 1000
    volume_reduction_factor: float = 0.5

    summarize_after_count: int = 100
    summary_sample_rate: float = 0.01

    always_drop_patterns: List[str] = field(default_factory=lambda: [
        r"^health",
        r"^readiness",
        r"^liveness",
        r"kube-probe",
        r"OPTIONS\s+/",
        r"favicon\.ico",
    ])

    always_pass_patterns: List[str] = field(default_factory=lambda: [
        r"error",
        r"exception",
        r"panic",
        r"fatal",
        r"crash",
        r"timeout",
        r"failed",
    ])


@dataclass
class LLMConfig:
    enabled: bool = False
    endpoint: str = ""
    model: str = "llama3"
    api_key: str = ""
    timeout_ms: int = 5000
    cache_ttl_seconds: int = 3600
    batch_size: int = 50
    max_queue_size: int = 10000
    cache_max_size: int = 100000


@dataclass
class SanitizeConfig:
    enabled: bool = True


@dataclass
class BouncerConfig:
    server: ServerConfig = field(default_factory=ServerConfig)
    sampling: SamplingConfig = field(default_factory=SamplingConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    sanitize: SanitizeConfig = field(default_factory=SanitizeConfig)


def _validate_keys(data: Dict[str, Any], valid_keys: Dict[str, set], path: str = "") -> List[str]:
    """Return list of unknown key warnings."""
    errors = []
    for key in data:
        full_key = f"{path}.{key}" if path else key
        if key not in valid_keys:
            errors.append(f"Unknown config key: '{full_key}'")
        elif isinstance(valid_keys[key], set) and isinstance(data[key], dict):
            for sub_key in data[key]:
                sub_full = f"{full_key}.{sub_key}"
                if sub_key not in valid_keys[key]:
                    errors.append(f"Unknown config key: '{sub_full}'")
    return errors


def _validate_ranges(config: BouncerConfig) -> List[str]:
    """Validate value ranges."""
    errors = []
    s = config.sampling

    if not (0.0 <= s.min_sample_rate <= s.max_sample_rate <= 1.0):
        errors.append(
            f"Invalid sample rate range: min={s.min_sample_rate}, max={s.max_sample_rate} "
            f"(must be 0 <= min <= max <= 1)"
        )
    if not (0.0 <= s.base_sample_rate <= 1.0):
        errors.append(f"base_sample_rate must be 0-1, got {s.base_sample_rate}")
    if not (0.0 <= s.error_sample_rate <= 1.0):
        errors.append(f"error_sample_rate must be 0-1, got {s.error_sample_rate}")
    if not (0.0 <= s.slow_sample_rate <= 1.0):
        errors.append(f"slow_sample_rate must be 0-1, got {s.slow_sample_rate}")
    if s.slow_threshold_ms < 0:
        errors.append(f"slow_threshold_ms must be >= 0, got {s.slow_threshold_ms}")
    if s.high_volume_threshold < 1:
        errors.append(f"high_volume_threshold must be >= 1, got {s.high_volume_threshold}")
    if s.summarize_after_count < 1:
        errors.append(f"summarize_after_count must be >= 1, got {s.summarize_after_count}")
    if not (0.0 < s.volume_reduction_factor <= 1.0):
        errors.append(f"volume_reduction_factor must be (0, 1], got {s.volume_reduction_factor}")

    srv = config.server
    if not (1 <= srv.grpc_port <= 65535):
        errors.append(f"grpc_port must be 1-65535, got {srv.grpc_port}")
    if not (1 <= srv.dashboard_port <= 65535):
        errors.append(f"dashboard_port must be 1-65535, got {srv.dashboard_port}")

    return errors


def _apply_section(target, data: dict):
    """Apply dict values to a dataclass, only for known fields."""
    for key, value in data.items():
        if hasattr(target, key):
            expected_type = type(getattr(target, key))
            if expected_type == float and isinstance(value, int):
                value = float(value)
            setattr(target, key, value)


def load_config(config_path: str = "bouncer.yaml") -> BouncerConfig:
    """
    Load and validate bouncer configuration from YAML.

    Fails fast on unknown keys or invalid values.
    Falls back to defaults if no config file found.
    """
    path = Path(config_path)
    config = BouncerConfig()

    if not path.exists():
        return config

    with open(path) as f:
        data = yaml.safe_load(f)

    if not data or not isinstance(data, dict):
        return config

    # Validate keys
    unknown = _validate_keys(data, _VALID_SCHEMA)
    if unknown:
        raise ConfigError(
            "Invalid configuration:\n  " + "\n  ".join(unknown) + "\n"
            "Remove unknown keys or check spelling."
        )

    # Apply sections
    if "server" in data and isinstance(data["server"], dict):
        _apply_section(config.server, data["server"])

    if "sampling" in data and isinstance(data["sampling"], dict):
        _apply_section(config.sampling, data["sampling"])

    if "llm" in data and isinstance(data["llm"], dict):
        _apply_section(config.llm, data["llm"])
        if config.llm.endpoint and not config.llm.enabled:
            config.llm.enabled = True

    if "sanitize" in data and isinstance(data["sanitize"], dict):
        _apply_section(config.sanitize, data["sanitize"])

    # Validate ranges
    range_errors = _validate_ranges(config)
    if range_errors:
        raise ConfigError(
            "Invalid configuration values:\n  " + "\n  ".join(range_errors)
        )

    return config
