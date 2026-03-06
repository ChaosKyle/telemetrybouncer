# Examples / Experimental

These are demo and experimental implementations. They are **not** the canonical runtime.

## What's Here

- `simple_bouncer_demo.py` - Original Python bouncer demo. Processes hardcoded test strings with simple rule matching. Not OTLP-compatible. Useful for understanding the basic concept.

- `go_agent_demo.go` - Go HTTP agent demo. Simple REST API for bounce decisions. Not OTLP-compatible. Different API contract from the canonical runtime.

## Canonical Runtime

The supported runtime is the `telemetrybouncer` Python package at the repo root:

```bash
python -m telemetrybouncer
```

See the main [README](../README.md) for setup and usage.
