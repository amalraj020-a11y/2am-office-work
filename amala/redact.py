"""Secret redaction applied to every log line, report and stored error."""
from __future__ import annotations

import os
import re

_PATTERNS = [
    re.compile(r"(ghp_|gho_|ghs_|github_pat_|sk-ant-|sk-|AIza|gsk_|xoxb-)[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{12,}"),
    re.compile(r"(?i)(x-access-token:)[^@\s]+"),
]
_SECRET_ENV_HINTS = ("KEY", "TOKEN", "SECRET", "PASS", "STORAGE_STATE", "AUTH")


def _secret_values() -> list[str]:
    values = []
    for name, value in os.environ.items():
        if value and len(value) >= 8 and any(hint in name.upper() for hint in _SECRET_ENV_HINTS):
            values.append(value)
    return sorted(values, key=len, reverse=True)


def redact(text: object) -> str:
    out = str(text)
    for value in _secret_values():
        out = out.replace(value, "[REDACTED]")
    for pattern in _PATTERNS:
        out = pattern.sub(lambda m: (m.group(1) if m.lastindex else "") + "[REDACTED]", out)
    return out
