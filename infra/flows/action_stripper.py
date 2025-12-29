"""Strip unsupported action types from Connect flow content.

The AWS Connect CreateContactFlow API rejects certain action types that work
in the Console. This module strips those actions and rewires transitions.

After deployment, these actions need to be added manually via the Console.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Set

# Action types that are truly unsupported by the CreateContactFlow API.
# NOTE: Most action types ARE supported. Previous errors were due to invalid ARN 
# references (old account IDs), not the action types themselves.
# The _has_invalid_resource_arn function handles stripping actions with bad ARNs.
UNSUPPORTED_FLOW_ACTION_TYPES: Set[str] = {
    # All standard action types are now properly supported with ARN substitution.
    # This set is intentionally empty - we rely on ARN replacement instead.
}


# Known old account IDs whose ARNs should be stripped (not valid in target account)
OLD_ACCOUNT_IDS: Set[str] = {
    "538393771272",  # Old us-east-1 account
    "647132523552",  # Old test account  
    "648867426675",  # Old us-west-2 account
}


def _has_invalid_resource_arn(action: Dict[str, Any]) -> bool:
    """Check if an action references a hardcoded ARN from an old account."""
    params = action.get("Parameters", {})
    if not isinstance(params, dict):
        return False
    
    # Check various parameter fields that might contain ARNs
    for key in ["ContactFlowId", "FlowId", "LambdaFunctionArn", "LexBot", "QueueId"]:
        value = params.get(key)
        if isinstance(value, str) and value.startswith("arn:aws:"):
            # Check if it's from an old account
            for old_account in OLD_ACCOUNT_IDS:
                if f":{old_account}:" in value:
                    return True
    
    return False


def strip_unsupported_actions(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Strip actions with unsupported types or invalid resources from flow content.
    
    Removes actions that the CreateContactFlow API rejects and rewires
    transitions to bypass the removed actions.
    
    Also strips actions with hardcoded ARNs from old accounts.
    
    Args:
        data: Flow content dictionary (should contain "Actions" list)
        
    Returns:
        Modified flow content with unsupported actions removed
    """
    result = copy.deepcopy(data)
    actions = result.get("Actions", [])
    if not isinstance(actions, list):
        return result
    
    # Find actions to remove
    actions_to_remove: Set[str] = set()
    stripped_types: List[str] = []
    action_by_id: Dict[str, Dict[str, Any]] = {}
    
    for action in actions:
        if isinstance(action, dict):
            action_id = action.get("Identifier", "")
            action_type = action.get("Type", "")
            action_by_id[action_id] = action
            
            # Check for unsupported action type
            if action_type in UNSUPPORTED_FLOW_ACTION_TYPES:
                actions_to_remove.add(action_id)
                stripped_types.append(action_type)
            # Check for hardcoded ARNs from old accounts
            elif _has_invalid_resource_arn(action):
                actions_to_remove.add(action_id)
                stripped_types.append(f"{action_type}[invalid-arn]")
    
    if not actions_to_remove:
        return result
    
    # Log what's being stripped
    action_summary: Dict[str, int] = {}
    for a in stripped_types:
        action_summary[a] = action_summary.get(a, 0) + 1
    summary_str = ", ".join(f"{k}({v})" for k, v in action_summary.items())
    print(f"[FlowPipeline] Stripping unsupported actions: {summary_str}")
    print(f"[FlowPipeline]    -> These actions need to be added manually via Console after deployment")
    
    # Build redirect map: action_id -> next_valid_action_id
    redirect_map: Dict[str, str] = {}
    for action_id in actions_to_remove:
        action = action_by_id.get(action_id, {})
        transitions = action.get("Transitions", {})
        next_action = transitions.get("NextAction")
        
        # Follow chain if next action is also being removed
        visited = {action_id}
        while next_action and next_action in actions_to_remove and next_action not in visited:
            visited.add(next_action)
            next_transitions = action_by_id.get(next_action, {}).get("Transitions", {})
            next_action = next_transitions.get("NextAction")
        
        # Use a fallback if we can't find a valid next action
        redirect_map[action_id] = next_action or ""
    
    # Rewire all transitions that point to removed actions
    for action in actions:
        if not isinstance(action, dict):
            continue
        transitions = action.get("Transitions", {})
        
        # Update NextAction
        if transitions.get("NextAction") in redirect_map:
            transitions["NextAction"] = redirect_map[transitions["NextAction"]]
        
        # Update Errors
        for error in transitions.get("Errors", []):
            if isinstance(error, dict) and error.get("NextAction") in redirect_map:
                error["NextAction"] = redirect_map[error["NextAction"]]
        
        # Update Conditions
        for cond in transitions.get("Conditions", []):
            if isinstance(cond, dict) and cond.get("NextAction") in redirect_map:
                cond["NextAction"] = redirect_map[cond["NextAction"]]
    
    # Update StartAction if it's being removed
    if result.get("StartAction") in redirect_map:
        result["StartAction"] = redirect_map[result["StartAction"]]
    
    # Remove the unsupported actions
    result["Actions"] = [a for a in actions if a.get("Identifier") not in actions_to_remove]
    
    # Clean up ActionMetadata
    metadata = result.get("Metadata", {})
    action_metadata = metadata.get("ActionMetadata", {})
    if isinstance(action_metadata, dict):
        for action_id in actions_to_remove:
            action_metadata.pop(action_id, None)
    
    return result

