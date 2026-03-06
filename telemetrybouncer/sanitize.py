"""
Sanitizer module for Telemetry Bouncer.
Strips PII and secrets before anything touches an LLM.
"""

import re


def sanitize(text: str) -> str:
    """
    Sanitize telemetry text by replacing sensitive patterns.

    Replaces:
    - IP addresses -> [IP]
    - Email addresses -> [EMAIL]
    - File paths -> [PATH]
    - API keys / tokens -> [SECRET]
    - Long number sequences (IDs, card numbers) -> [NUM]
    """
    # IP addresses (v4)
    text = re.sub(
        r'\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b',
        '[IP]',
        text
    )

    # Email addresses
    text = re.sub(
        r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
        '[EMAIL]',
        text
    )

    # File paths (Unix and Windows)
    text = re.sub(
        r'(/[a-zA-Z0-9_.-]+)+/?',
        '[PATH]',
        text
    )
    text = re.sub(
        r'[A-Za-z]:\\(?:[^\\/:*?"<>|\r\n]+\\)*[^\\/:*?"<>|\r\n]*',
        '[PATH]',
        text
    )

    # Common secret patterns (API keys, tokens)
    text = re.sub(
        r'\b(api[_-]?key|token|secret|password|auth)["\']?\s*[:=]\s*["\']?[A-Za-z0-9_-]{16,}["\']?',
        r'\1=[SECRET]',
        text,
        flags=re.IGNORECASE
    )

    # Long number sequences (IDs, card numbers, etc.)
    text = re.sub(
        r'\b\d{6,}\b',
        '[NUM]',
        text
    )

    return text
