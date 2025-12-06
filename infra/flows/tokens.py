"""Token registration and serialization helpers for contact flows."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, Mapping, MutableMapping

import aws_cdk as cdk


class _TokenPlaceholder:
    __slots__ = ("token_name",)

    def __init__(self, token_name: str) -> None:
        self.token_name = token_name


@dataclass
class TokenRegistry:
    """Keeps track of flow tokens that should be inlined in serialized content."""

    lookup: MutableMapping[str, str] = field(default_factory=dict)
    values: MutableMapping[str, Any] = field(default_factory=dict)

    def register(self, legacy_identifier: str, token_name: str, token_value: Any) -> None:
        self.lookup[legacy_identifier] = token_name
        self.values[token_name] = token_value

    def placeholder_for(self, value: str) -> _TokenPlaceholder | None:
        token_name = self.lookup.get(value)
        if token_name:
            return _TokenPlaceholder(token_name)
        return None

    def stringify(self, data: Any) -> Any:
        return _stringify_with_tokens(data, self.values)


def _stringify_with_tokens(data: Any, token_values: Mapping[str, Any]) -> Any:
    used_keys: set[str] = set()

    def _default(o: Any) -> str:
        if isinstance(o, _TokenPlaceholder):
            used_keys.add(o.token_name)
            return f"@@TOKEN::{o.token_name}@@"
        raise TypeError(f"Object of type {type(o).__name__} is not JSON serializable")

    json_str = json.dumps(data, default=_default)
    if not used_keys:
        return json_str

    segments: list[Any] = []
    cursor = 0
    placeholder = "@@TOKEN::"
    while True:
        idx = json_str.find(placeholder, cursor)
        if idx == -1:
            segments.append(json_str[cursor:])
            break
        segments.append(json_str[cursor:idx])
        end_idx = json_str.find("@@", idx + len(placeholder))
        if end_idx == -1:
            raise ValueError("Malformed token placeholder in serialized contact flow content.")
        token_name = json_str[idx + len(placeholder) : end_idx]
        if token_name not in token_values:
            raise ValueError(f"Missing token value for placeholder '{token_name}'.")
        segments.append(token_values[token_name])
        cursor = end_idx + len("@@")

    return cdk.Fn.join("", [segment for segment in segments if segment != ""])

