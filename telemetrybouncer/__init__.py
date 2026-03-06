"""
Telemetry Bouncer - Your telemetry gets bounced at the door.

OpenTelemetry-native telemetry filtering proxy. Reduces observability costs
by intelligently filtering spans while preserving debugging value.
"""

__version__ = "0.2.0"

from telemetrybouncer.config import BouncerConfig, load_config
from telemetrybouncer.engine import SmartBouncer, Decision, SpanContext
