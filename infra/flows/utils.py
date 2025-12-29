"""Low-level helpers shared across flow processing modules."""

from __future__ import annotations

import re
from typing import Iterable, Iterator


_GUID_RE = re.compile(r"^[0-9a-fA-F-]{32,}$")


def as_ssm_ref(value: str | None) -> str | None:
    """
    Process a value for use in flow content.
    
    This function is aware of different value types:
    1. Direct ARNs (arn:aws:...) - returned as-is since they don't need SSM resolution
    2. CDK Tokens (${Token[...]} or {{...}}) - returned as-is since they'll be resolved by CDK
    3. SSM paths (/connect/...) - return None (SSM references are no longer used)
    4. Empty/None values - return None
    
    IMPORTANT: This function does NOT create SSM references.
    All resource ARNs should be passed as direct values.
    """
    if not value:
        return None
    
    # If it's an empty string or whitespace only, return None
    if not value.strip():
        return None
    
    # If it's already a direct ARN, return as-is
    if value.startswith("arn:aws:"):
        return value
    
    # If it's a CDK token, return as-is
    if "${Token[" in value or "{{Token[" in value:
        return value
    
    # If it contains resolve:ssm syntax, return None (we no longer use SSM)
    if value.startswith("{{resolve:ssm:") and value.endswith("}}"):
        return None
    
    # If it starts with ${ and ends with }, it's likely a CloudFormation intrinsic
    if value.startswith("${") and value.endswith("}"):
        return value
    
    # If it looks like a Contact Attribute reference, return as-is
    if value.startswith("$."):
        return value
    
    # If it's an SSM path, return None (we no longer create SSM references)
    if value.startswith("/"):
        return None
    
    # For any other value, return as-is (might be a direct value or placeholder)
    return value


def as_ssm_ref_string(param_name: str | None) -> str | None:
    """
    DEPRECATED: Do not use - SSM references are no longer used for ARN resolution.
    Use direct ARN values instead.
    """
    if not param_name:
        return None
    return as_ssm_ref(param_name)


def is_ssm_ref(value: str) -> bool:
    """Check if a value is an SSM dynamic reference."""
    return value.startswith("{{resolve:ssm:") and value.endswith("}}")


def normalize_lookup_keys(value: str) -> Iterator[str]:
    """Generate common variations of a scalar so replacement maps can match reliably."""
    yield value
    stripped = value.strip()
    if stripped != value:
        yield stripped
    if stripped != stripped.strip('"'):
        yield stripped.strip('"')
    lower = stripped.lower()
    if lower != stripped:
        yield lower
    if "/" in stripped:
        yield stripped.rsplit("/", 1)[-1]
    if _GUID_RE.match(stripped):
        yield stripped.lower()


def iter_strings(container: Iterable[str]) -> Iterator[str]:
    for item in container:
        if item:
            yield item
