"""Scrub secrets and shrink large payloads before anything is written to disk."""

from __future__ import annotations

import json
import re
from typing import Any

REDACTED = "[REDACTED]"

# Dict keys whose values are always hidden. Keys are normalized (lowercase, no - or _).
_KEY_SUBSTRINGS = (
    "password", "passwd", "secret", "token", "apikey", "authorization", "cookie",
    "sessionid", "privatekey", "credential", "accesskey",
)
_KEY_EXACT = {"auth", "pwd", "pass", "otp", "pin", "cvv", "cvc", "ssn"}


def is_sensitive_key(key: str) -> bool:
    norm = key.lower().replace("_", "").replace("-", "")
    return norm in _KEY_EXACT or any(s in norm for s in _KEY_SUBSTRINGS)


# Secret-looking substrings inside free text.
SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),                 # OpenAI / Anthropic style
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),             # GitHub tokens
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),                     # AWS access key id
    re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),          # Slack
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),               # Google API key
    re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+"),  # JWT
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-~+/]{12,}=*"),
    re.compile(r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key)\s*[=:]\s*\S+"),
]


def redact_text(text: str) -> str:
    for pattern in SECRET_PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


def truncate(text: str, max_chars: int) -> str:
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    return text[:max_chars] + f"... [truncated {len(text) - max_chars} chars]"


def redact(value: Any, max_chars: int = 0) -> Any:
    """Recursively redact secrets; truncate each string to ``max_chars`` (0 = no limit)."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if isinstance(k, str) and is_sensitive_key(k) and v not in (None, "", [], {}):
                out[k] = REDACTED
            else:
                out[k] = redact(v, max_chars)
        return out
    if isinstance(value, (list, tuple)):
        return [redact(v, max_chars) for v in value]
    if isinstance(value, str):
        return truncate(redact_text(value), max_chars)
    return value


def compact(value: Any, max_chars: int) -> Any:
    """Redact, then cap the *whole* serialized value at ``max_chars``.

    Small values keep their structure; big ones become a truncated JSON string.
    """
    cleaned = redact(value)
    serialized = cleaned if isinstance(cleaned, str) else json.dumps(
        cleaned, ensure_ascii=False, default=str
    )
    if len(serialized) <= max_chars:
        return cleaned
    return truncate(serialized, max_chars)
