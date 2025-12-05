"""Replace hard-coded identifiers in flow templates with SSM references."""

from __future__ import annotations

from typing import Any, Mapping

from .tokens import TokenRegistry
from .utils import as_ssm_ref, is_ssm_ref, normalize_lookup_keys


def replace_identifiers(
    obj: Any,
    mapping: Mapping[str, str],
    token_registry: TokenRegistry,
) -> Any:
    """Walk the template and substitute identifiers using the provided mapping."""

    def _walk(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: _walk(v) for k, v in value.items()}
        if isinstance(value, list):
            return [_walk(item) for item in value]
        if isinstance(value, str):
            placeholder = token_registry.placeholder_for(value)
            if placeholder:
                return placeholder
            if is_ssm_ref(value):
                return value
            for variant in normalize_lookup_keys(value):
                param_name = mapping.get(variant)
                if param_name:
                    ref = as_ssm_ref(param_name)
                    if ref:
                        return ref
            return value
        return value

    return _walk(obj)

