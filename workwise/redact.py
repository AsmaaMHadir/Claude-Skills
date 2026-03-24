"""
WorkWise PII Redaction - Lightweight regex-based sensitive data detection.
Scans text for structured PII patterns and replaces them with [REDACTED].

Usage:
    from redact import redact_text
    clean = redact_text("Call me at 123-45-6789 or pay with 4111111111111111")
"""

import re

# ---------------------------------------------------------------------------
# Credit card detection (with Luhn validation)
# ---------------------------------------------------------------------------

_CC_PATTERN = re.compile(
    r"\b(?:"
    r"4\d{3}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}"      # Visa
    r"|5[1-5]\d{2}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}" # Mastercard
    r"|3[47]\d{2}[\s-]?\d{6}[\s-]?\d{5}"              # Amex
    r"|6(?:011|5\d{2})[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}"  # Discover
    r")\b"
)


def _luhn_check(number: str) -> bool:
    digits = [int(d) for d in number if d.isdigit()]
    if len(digits) < 13 or len(digits) > 19:
        return False
    checksum = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        checksum += d
    return checksum % 10 == 0


# ---------------------------------------------------------------------------
# Other PII patterns
# ---------------------------------------------------------------------------

_PATTERNS: list[tuple[str, re.Pattern]] = [
    # US Social Security Number
    ("SSN", re.compile(r"\b(?!000|666|9\d{2})\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b")),

    # AWS access key
    ("AWS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),

    # Generic API key / secret near keywords (high-entropy 32+ char strings)
    ("API_SECRET", re.compile(
        r"(?i)(?:api[_-]?key|api[_-]?secret|secret[_-]?key|access[_-]?token|auth[_-]?token"
        r"|bearer|password|passwd|pwd)"
        r"[\s:=]+['\"]?([A-Za-z0-9+/=_\-]{32,})['\"]?"
    )),

    # Generic long hex/base64 tokens (standalone, 40+ chars)
    ("TOKEN", re.compile(r"\b[A-Fa-f0-9]{40,}\b")),

    # Private key headers
    ("PRIVATE_KEY", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----")),

    # Email addresses
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")),

    # IBAN
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{4}\d{7}(?:[A-Z0-9]?){0,16}\b")),
]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def redact_text(text: str) -> str:
    """Replace detected PII patterns with [REDACTED] tags."""
    if not text:
        return text

    # Credit cards (with Luhn validation to reduce false positives)
    def _redact_cc(match: re.Match) -> str:
        raw = match.group()
        if _luhn_check(raw):
            return "[REDACTED:CC]"
        return raw

    text = _CC_PATTERN.sub(_redact_cc, text)

    # All other patterns
    for label, pattern in _PATTERNS:
        text = pattern.sub(f"[REDACTED:{label}]", text)

    return text


def contains_pii(text: str) -> bool:
    """Check if text contains any detectable PII (without modifying it)."""
    if not text:
        return False
    if _CC_PATTERN.search(text):
        for m in _CC_PATTERN.finditer(text):
            if _luhn_check(m.group()):
                return True
    for _, pattern in _PATTERNS:
        if pattern.search(text):
            return True
    return False