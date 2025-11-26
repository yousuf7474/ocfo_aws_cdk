"""Prompt rewriting helpers."""

from __future__ import annotations

from typing import Any

from .utils import as_ssm_ref


def rewrite_prompts(obj: Any, prompt_param_name: str | None) -> Any:
    prompt_ref = as_ssm_ref(prompt_param_name)
    if not prompt_ref:
        return obj

    def _walk(value: Any) -> Any:
        if isinstance(value, dict):
            updated = {}
            for key, val in value.items():
                if key == "PromptId" and isinstance(val, str) and "/prompt/" in val:
                    updated[key] = prompt_ref
                else:
                    updated[key] = _walk(val)
            return updated
        if isinstance(value, list):
            return [_walk(item) for item in value]
        if isinstance(value, str):
            if value.startswith("arn:aws:connect:") and "/prompt/" in value:
                return prompt_ref
        return value

    return _walk(obj)

