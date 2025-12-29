"""Remove Connect editor-only metadata that the API rejects."""

from __future__ import annotations

from typing import Any


def strip_editor_artifacts(obj: Any) -> Any:
    """
    Remove editor-only artifacts from flow content:
    - 'audio' arrays (editor preview data)
    - Empty arrays (e.g. dynamicParams: []) which cause CloudFormation validation errors
      with pattern .*\S.* (requires non-whitespace content)
    """
    def _walk(value: Any) -> Any:
        if isinstance(value, dict):
            cleaned = {}
            for key, val in value.items():
                # Skip 'audio' arrays (editor preview data)
                if key == "audio" and isinstance(val, list):
                    continue
                # Skip empty arrays (cause CloudFormation validation errors)
                if isinstance(val, list) and len(val) == 0:
                    continue
                cleaned[key] = _walk(val)
            return cleaned
        if isinstance(value, list):
            return [_walk(item) for item in value]
        return value

    return _walk(obj)

