"""
CLI entrypoint for Telemetry Bouncer.

Usage:
    python -m telemetrybouncer                    # default config
    python -m telemetrybouncer -c bouncer.yaml    # custom config
    python -m telemetrybouncer --help
"""

import argparse
import os
import sys

from telemetrybouncer.config import load_config, ConfigError


def main():
    parser = argparse.ArgumentParser(
        prog="telemetrybouncer",
        description="Telemetry Bouncer - OTLP filtering proxy",
    )
    parser.add_argument(
        "-c", "--config",
        default=os.environ.get("BOUNCER_CONFIG", "bouncer.yaml"),
        help="Path to bouncer.yaml config file (default: bouncer.yaml or $BOUNCER_CONFIG)",
    )
    parser.add_argument(
        "--version", action="store_true",
        help="Print version and exit",
    )

    args = parser.parse_args()

    if args.version:
        from telemetrybouncer import __version__
        print(f"telemetrybouncer {__version__}")
        sys.exit(0)

    try:
        config = load_config(args.config)
    except ConfigError as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        sys.exit(1)

    from telemetrybouncer.server import serve
    serve(config)


if __name__ == "__main__":
    main()
