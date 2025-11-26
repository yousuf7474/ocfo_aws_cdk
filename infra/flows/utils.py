"""Low-level helpers shared across flow processing modules."""

from __future__ import annotations

import re
from typing import Iterable, Iterator


_GUID_RE = re.compile(r"^[0-9a-fA-F-]{32,}$")


def as_ssm_ref(param_name: str | None) -> str | None:
    """Render an SSM parameter name as a dynamic reference string."""
    if not param_name:
        return None
    if param_name.startswith("{{resolve:ssm:"):
        return param_name
    return f"{{{{resolve:ssm:{param_name}}}}}"


def is_ssm_ref(value: str) -> bool:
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

