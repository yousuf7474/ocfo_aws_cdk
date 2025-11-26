"""Remove Connect editor-only metadata that the API rejects."""

from __future__ import annotations

from typing import Any


def strip_editor_artifacts(obj: Any) -> Any:
    def _walk(value: Any) -> Any:
        if isinstance(value, dict):
            cleaned = {}
            for key, val in value.items():
                if key == "audio" and isinstance(val, list):
                    continue
                cleaned[key] = _walk(val)
            return cleaned
        if isinstance(value, list):
            return [_walk(item) for item in value]
        return value

    return _walk(obj)

