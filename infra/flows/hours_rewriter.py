"""Replace any HoursOfOperationId references in a template."""

from __future__ import annotations

from typing import Any

from .utils import as_ssm_ref


def rewrite_hours(obj: Any, param_name: str | None) -> Any:
    ref = as_ssm_ref(param_name)
    if not ref:
        return obj

    def _walk(value: Any) -> Any:
        if isinstance(value, dict):
            updated = {}
            for key, val in value.items():
                if key == "HoursOfOperationId":
                    updated[key] = ref
                else:
                    updated[key] = _walk(val)
            return updated
        if isinstance(value, list):
            return [_walk(item) for item in value]
        return value

    return _walk(obj)

