"""Removes secrets from anything that is logged, stored or returned.

Redaction works on key names and on value shapes, because a token can arrive
under an innocent key (for example inside a tool's free-text output). The
patterns live in ``core/constants.py``.
"""

import re
from collections.abc import Mapping
from functools import cache
from typing import Any

from mcp_hub.core.constants import REDACTION

REDACTED = "[REDACTED]"


@cache
def _sensitive_key() -> re.Pattern[str]:
    return re.compile(REDACTION.sensitive_key_pattern, re.IGNORECASE)


@cache
def _secret_values() -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern, re.IGNORECASE) for pattern in REDACTION.secret_value_patterns)


def is_sensitive_key(key: str) -> bool:
    return bool(_sensitive_key().search(key))


def redact_text(text: str) -> str:
    for pattern in _secret_values():
        text = pattern.sub(REDACTED, text)
    return text


def _redact_mapping(value: Mapping[Any, Any], depth: int) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, item in value.items():
        name = str(key)
        cleaned[name] = REDACTED if is_sensitive_key(name) else redact(item, depth=depth + 1)
    return cleaned


def redact(value: Any, *, depth: int = 0) -> Any:
    """Return a copy of ``value`` with sensitive keys and secret-shaped strings replaced."""
    if depth > REDACTION.max_depth:
        return REDACTED
    if isinstance(value, Mapping):
        return _redact_mapping(value, depth)
    if isinstance(value, list | tuple):
        return [redact(item, depth=depth + 1) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value
