"""Low-risk action normalization helpers."""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, Mapping

from .utils import as_ssm_ref


def normalize_actions(
    data: Dict[str, Any],
    *,
    wisdom_assistant_param: str | None,
    allow_input_timeout_error: bool,
) -> Dict[str, Any]:
    del allow_input_timeout_error  # Reserved for future use

    actions = data.get("Actions")
    if not isinstance(actions, list):
        return data

    id_map: Dict[str, str] = {}
    used_ids: set[str] = set()

    for idx, action in enumerate(actions):
        if not isinstance(action, dict):
            continue
        raw_id = action.get("Identifier")
        sanitized = _sanitize_identifier(raw_id, idx, used_ids)
        action["Identifier"] = sanitized
        id_map[str(raw_id)] = sanitized
        _normalize_action_parameters(action, wisdom_assistant_param)

    for action in actions:
        if not isinstance(action, dict):
            continue
        _rewrite_transitions(action.get("Transitions"), id_map)

    _rewrite_start_action(data, id_map)
    _rewrite_metadata(data.get("Metadata"), id_map)
    return data


def _sanitize_identifier(raw_id: Any, idx: int, used_ids: set[str]) -> str:
    fallback = f"Action{idx}"
    if isinstance(raw_id, str) and raw_id.strip():
        candidate = re.sub(r"[^A-Za-z0-9_-]", "-", raw_id.strip()) or fallback
    else:
        candidate = fallback
    unique = candidate
    counter = 1
    while unique in used_ids:
        unique = f"{candidate}_{counter}"
        counter += 1
    used_ids.add(unique)
    return unique


def _normalize_action_parameters(action: Dict[str, Any], wisdom_param: str | None) -> None:
    params = action.get("Parameters")
    if not isinstance(params, dict):
        return
    wisdom_arn = params.get("WisdomAssistantArn")
    if isinstance(wisdom_arn, str):
        if wisdom_param:
            ref = as_ssm_ref(wisdom_param)
            if ref:
                params["WisdomAssistantArn"] = ref
        else:
            action["Type"] = "MessageParticipant"
            action["Parameters"] = {
                "Text": "Knowledge assistant is not configured in this environment."
            }


def _rewrite_transitions(transitions: Any, id_map: Mapping[str, str]) -> None:
    if not isinstance(transitions, dict):
        return
    next_action = transitions.get("NextAction")
    if isinstance(next_action, str) and next_action in id_map:
        transitions["NextAction"] = id_map[next_action]

    for key in ("Conditions", "Errors"):
        entries = transitions.get(key)
        if isinstance(entries, list):
            for entry in entries:
                if isinstance(entry, dict):
                    na = entry.get("NextAction")
                    if isinstance(na, str) and na in id_map:
                        entry["NextAction"] = id_map[na]


def _rewrite_start_action(data: Dict[str, Any], id_map: Mapping[str, str]) -> None:
    start = data.get("StartAction")
    if isinstance(start, str) and start in id_map:
        data["StartAction"] = id_map[start]


def _rewrite_metadata(metadata: Any, id_map: Mapping[str, str]) -> None:
    if not isinstance(metadata, dict):
        return
    action_meta = metadata.get("ActionMetadata")
    if not isinstance(action_meta, dict):
        return
    rewritten: Dict[str, Any] = {}
    for raw_key, meta in action_meta.items():
        meta_copy = copy.deepcopy(meta)
        if isinstance(meta_copy, dict):
            children = meta_copy.get("children")
            if isinstance(children, list):
                meta_copy["children"] = [id_map.get(str(child), child) for child in children]
            fragments = meta_copy.get("fragments")
            if isinstance(fragments, dict):
                meta_copy["fragments"] = {
                    frag_key: id_map.get(str(target), target) for frag_key, target in fragments.items()
                }
        rewritten[id_map.get(str(raw_key), raw_key)] = meta_copy
    metadata["ActionMetadata"] = rewritten

