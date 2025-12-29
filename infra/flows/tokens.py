"""Token registration and serialization helpers for contact flows.

Supports deploy-time resolution of registered CDK tokens.

IMPORTANT: SSM parameter references are NO LONGER used. All ARN values
should be passed as direct CDK tokens or string values.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Mapping, MutableMapping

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
    """
    Serialize flow data to JSON with proper CloudFormation deploy-time resolution.
    
    Handles _TokenPlaceholder objects which represent registered CDK tokens.
    
    Uses Fn.join() when CDK tokens are present to allow CloudFormation
    to resolve values at deploy time rather than synth time.
    """
    used_token_keys: set[str] = set()

    def _default(o: Any) -> str:
        if isinstance(o, _TokenPlaceholder):
            used_token_keys.add(o.token_name)
            return f"@@TOKEN::{o.token_name}@@"
        raise TypeError(f"Object of type {type(o).__name__} is not JSON serializable")

    json_str = json.dumps(data, default=_default)
    
    # If no token placeholders, return plain JSON string
    if not used_token_keys:
        return json_str

    # Parse the JSON string and substitute placeholders with CDK values
    segments: list[Any] = []
    cursor = 0
    
    while cursor < len(json_str):
        # Find next TOKEN placeholder
        token_idx = json_str.find("@@TOKEN::", cursor)
        
        if token_idx < 0:
            # No more placeholders, add remaining string
            if cursor < len(json_str):
                segments.append(json_str[cursor:])
            break
        
        # Add text before the placeholder
        if token_idx > cursor:
            segments.append(json_str[cursor:token_idx])
        
        # Find end of placeholder
        prefix = "@@TOKEN::"
        end_idx = json_str.find("@@", token_idx + len(prefix))
        if end_idx == -1:
            raise ValueError("Malformed TOKEN placeholder in serialized contact flow content.")
        
        placeholder_id = json_str[token_idx + len(prefix):end_idx]
        
        if placeholder_id not in token_values:
            raise ValueError(f"Missing token value for placeholder '{placeholder_id}'.")
        segments.append(token_values[placeholder_id])
        
        cursor = end_idx + 2  # Skip past closing @@

    # Use Fn.join to combine segments - this creates a proper CloudFormation template
    # that resolves CDK tokens at deploy time
    return cdk.Fn.join("", [segment for segment in segments if segment != ""])
