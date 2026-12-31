"""Input validators. Each returns the cleaned value or raises ValueError."""

import re

_NAME_RE = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_.-]*")
MAX_NAME = 40


def vm_name(value: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("VM name must not be empty")
    if len(value) > MAX_NAME:
        raise ValueError("VM name longer than %d characters" % MAX_NAME)
    if value.startswith("-"):
        raise ValueError("VM name must not start with '-'")
    if not _NAME_RE.fullmatch(value):
        raise ValueError("VM name may only use letters, digits, '-', '_' and '.'")
    return value


def local_path(value: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("path must not be empty")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("path contains control characters")
    if value.startswith("-"):
        raise ValueError("path must not start with '-'")
    if ".." in value.replace("\\", "/").split("/"):
        raise ValueError("path must not contain '..' components")
    return value


def positive_int(value, name: str = "value") -> int:
    msg = "%s must be a positive integer" % name
    if isinstance(value, bool):
        raise ValueError(msg)
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValueError(msg) from None
    if isinstance(value, float) and value != n:
        raise ValueError(msg)
    if n <= 0:
        raise ValueError(msg)
    return n
