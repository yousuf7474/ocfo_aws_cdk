from __future__ import annotations

import re
_DNS_ALLOWED = re.compile(r"[^a-z0-9-]")
_HYPHEN_ALLOWED = re.compile(r"[^A-Za-z0-9-]")


def dns_compliant_name(*parts: str, fallback: str = "bucket", max_length: int = 63) -> str:
    """
    Build an S3/Route53-safe DNS name (lowercase letters, numbers, hyphens).
    Ensures the result starts with an alphanumeric character and is between
    3 and `max_length` characters.
    """
    flattened: list[str] = []
    for raw in parts:
        if raw is None:
            continue
        value = str(raw).strip()
        if not value:
            continue
        normalized = _DNS_ALLOWED.sub("-", value.lower())
        normalized = re.sub(r"-{2,}", "-", normalized).strip("-")
        if normalized:
            flattened.append(normalized)

    name = "-".join(flattened).strip("-")
    if not name:
        name = fallback.lower()
    if not name[0].isalnum():
        name = f"a{name}"
    if len(name) > max_length:
        name = name[:max_length].rstrip("-")
        if not name:
            name = fallback.lower()
    while len(name) < 3:
        name = f"{name}a"
    return name


def hyphenated_identifier(
    value: str,
    *,
    fallback: str = "resource",
    lowercase: bool = False,
    max_length: int = 63,
    ensure_start_alnum: bool = True,
) -> str:
    """
    Sanitize an identifier so it only contains letters, numbers, or hyphens.
    Useful for resource names that must start with an alphanumeric character.
    """
    sanitized = _HYPHEN_ALLOWED.sub("-", (value or "").strip())
    sanitized = re.sub(r"-{2,}", "-", sanitized).strip("-")
    if not sanitized:
        sanitized = fallback
    if lowercase:
        sanitized = sanitized.lower()
    if ensure_start_alnum and not sanitized[0].isalnum():
        sanitized = f"a{sanitized}"
    if len(sanitized) > max_length:
        sanitized = sanitized[:max_length].rstrip("-")
        if not sanitized:
            sanitized = fallback.lower() if lowercase else fallback
    return sanitized


