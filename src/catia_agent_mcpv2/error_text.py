"""Bound public diagnostics and redact common credential assignments."""
from __future__ import annotations

import re

from pydantic import ValidationError


def public_error(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        # ValidationError.__str__ embeds input values, which may contain credentials.
        return safe_message("; ".join(f"{'.'.join(map(str, e['loc']))}: {e['type']}"
                                     for e in exc.errors(include_input=False, include_context=False)[:20]))
    return safe_message(str(exc))


def safe_message(message: str) -> str:
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", message)
    text = re.sub(r"(?i)\bBearer\s+[^\s,;}]+", "Bearer [REDACTED]", text)
    text = re.sub(r"(?i)\b(authorization|password|secret|api[_-]?key|access[_-]?token|token)\b[\"']?\s*[:=]\s*(?:[\"'][^\"']*[\"']|[^\s,;}]+)",
                  r"\1=[REDACTED]", text)
    return text[:2000]
