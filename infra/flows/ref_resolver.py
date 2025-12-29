"""Resolve Ref placeholders in flow content.

The exported flow JSON files contain placeholder objects like:
- {"Ref": "LexBotAliasArn", "name": "BotName", "alias": "dev"}
- {"Ref": "LambdaArn", "name": "LambdaName"}
- {"Ref": "ConnectHoursId", "name": "HoursName"}
- {"Ref": "ConnectQueueId", "name": "QueueName"}
- {"Ref": "ConnectPromptId", "name": "PromptName"}
- {"Ref": "ConnectFlowId", "name": "FlowName"}

This module walks the flow content and replaces these placeholders with
DIRECT ARN values (CDK tokens) that CloudFormation can resolve at deploy time.

IMPORTANT: This module does NOT use SSM references. All ARN values must be
passed directly as CDK tokens or actual ARN strings.
"""

from __future__ import annotations

import re
from typing import Any, Mapping, Optional


# Map hours display names to their internal keys
# This is needed because flow files use display names, but hours_arns uses internal keys
HOURS_NAME_TO_KEY = {
    "CCU-Hours": "ccu",
    "CCU-Callback-Hours": "ccu_callback",
    "CCU Central Collection Unit": "ccu",
    "OFT-Hours": "oft",
    "OFT-Callback-Hours": "oft_callback",
    "OFT-UProperty-Callback": "oft_callback",
    "OFT Unclaimed Property": "oft",
    "OCIO-Hours": "ocio",
    "OCIO-Callback-Hours": "sd_callback",
    "Service Desk": "ocio",
    "Service Desk Callback Hours": "sd_callback",
    "DIFS-Hours": "difs",
    "DIFS-Callback-Hours": "difs_callback",
    "OFOS-DIFS": "difs",
}


# Map queue display names to their internal keys
# NOTE: Queues are now stored by their exact JSON name in queues_stack.py
# This mapping provides backwards compatibility for older key formats
QUEUE_NAME_TO_KEY = {
    # OCIO Service Desk queues (stored by exact JSON name)
    "OCIO-SD-CallbackQueue": "OCIO-SD-CallbackQueue",
    "OCIO-SD-PasswordResetAccountUnlock": "OCIO-SD-PasswordResetAccountUnlock",
    "OCIO-SD-VIPQueue": "OCIO-SD-VIPQueue",
    "OCIO-SD-StatusCheck": "OCIO-SD-StatusCheck",
    "OCIO-SD-VPNQuery": "OCIO-SD-VPNQuery",
    "OCIO-SD-ApplicationRequest": "OCIO-SD-ApplicationRequest",
    "OCIO-SD-EquipmentRequest": "OCIO-SD-EquipmentRequest",
    "OCIO-SD-OtherRequests": "OCIO-SD-OtherRequests",
    # OFT Unclaimed Property queues
    "OFT_UnclaimedProperty_CallbackQueue": "OFT_UnclaimedProperty_CallbackQueue",
    "OFT-UProperty-Callback": "OFT-UProperty-Callback",
    "OFT-UProperty-SearchProperty": "OFT-UProperty-SearchProperty",
    "OFT-UProperty-ClaimProperty": "OFT-UProperty-ClaimProperty",
    "OFT-UProperty-HolderReporting": "OFT-UProperty-HolderReporting",
    "OFT-UProperty-AuditLetter": "OFT-UProperty-AuditLetter",
    "OFT-UProperty-OtherLetters": "OFT-UProperty-OtherLetters",
    # OFT CCU queues
    "OFT-CCU-CallbackQueue": "OFT-CCU-CallbackQueue",
    "OFT-CCU-GeneralQueue": "OFT-CCU-GeneralQueue",
    "OFT-CCU-OtherQueue": "OFT-CCU-OtherQueue",
    "OFT-CCU-DMVQueue": "OFT-CCU-DMVQueue",
    "OFT-CCU-CarBootQueue": "OFT-CCU-CarBootQueue",
    "OtherQueue": "OtherQueue",
    "DMVQueue": "DMVQueue",
    "CarBootQueue": "CarBootQueue",
    # DIFS queues
    "OCFO_DIFS_GeneralQueue": "OCFO_DIFS_GeneralQueue",
    "OCFO_DIFS_CallbackQueue": "OCFO_DIFS_CallbackQueue",
    "OFOS-DIFS-GeneralQueue": "OCFO_DIFS_GeneralQueue",
    "OFOS-DIFS-CallbackQueue": "OCFO_DIFS_CallbackQueue",
    "DIFSGeneralQueue": "OCFO_DIFS_GeneralQueue",
    "DIFS_CallbackQueue": "OCFO_DIFS_CallbackQueue",
    # OCFO UP queues (old naming convention)
    "OCFO_UP_SearchQueue": "OCFO_UP_SearchQueue",
    "OCFO_UP_ClaimsPropertyQueue": "OCFO_UP_ClaimsPropertyQueue",
    "OCFO_UP_HolderReportQueue": "OCFO_UP_HolderReportQueue",
    "OCFO_UP_AuditLetterQueue": "OCFO_UP_AuditLetterQueue",
    "OCFO_UP_OtherLettersQueue": "OCFO_UP_OtherLettersQueue",
}


def resolve_refs(
    obj: Any,
    *,
    project: str,
    environment_name: str,
    lambda_arns: Mapping[str, str] | None = None,
    lex_arns: Mapping[str, str] | None = None,
    hours_arns: Mapping[str, str] | None = None,
    queue_arns: Mapping[str, str] | None = None,
    prompt_arns: Mapping[str, str] | None = None,
    flow_arns: Mapping[str, str] | None = None,
    module_arns: Mapping[str, str] | None = None,
    debug: bool = False,
) -> Any:
    """
    Walk the flow content and resolve Ref placeholders with DIRECT ARNs.
    
    IMPORTANT: This function uses direct ARN values, NOT SSM references.
    All ARN mappings must contain actual ARN values (or CDK tokens that resolve to ARNs).
    If a resource is not found in the mappings, the placeholder is left unchanged
    and the action may be stripped later by action_stripper.
    
    Args:
        obj: Flow content to process
        project: Project name (unused, kept for API compatibility)
        environment_name: Environment name (unused, kept for API compatibility)
        lambda_arns: Mapping of Lambda name -> ARN
        lex_arns: Mapping of bot name -> ARN
        hours_arns: Mapping of hours name -> ARN
        queue_arns: Mapping of queue name -> ARN
        prompt_arns: Mapping of prompt name -> ARN
        flow_arns: Mapping of flow name -> ARN
        module_arns: Mapping of module name -> ARN
        debug: If True, print detailed debug information about lookups
        
    Returns:
        Flow content with Ref placeholders resolved to direct ARNs
    """
    # Print available keys for debugging
    if debug:
        print(f"[RefResolver] Available lambda_arns keys: {list(lambda_arns.keys()) if lambda_arns else []}")
        print(f"[RefResolver] Available lex_arns keys: {list(lex_arns.keys()) if lex_arns else []}")
        print(f"[RefResolver] Available queue_arns keys: {list(queue_arns.keys()) if queue_arns else []}")
        print(f"[RefResolver] Available hours_arns keys: {list(hours_arns.keys()) if hours_arns else []}")
        print(f"[RefResolver] Available module_arns keys: {list(module_arns.keys()) if module_arns else []}")
    
    def _normalize_name(name: str) -> str:
        """Normalize a resource name for lookup (lowercase, strip extra chars)."""
        return re.sub(r"[^a-zA-Z0-9-]", "-", name).lower()
    
    def _find_in_mapping(name: str, mapping: Mapping[str, str] | None) -> str | None:
        """Find a value in a mapping using exact or normalized name matching."""
        if not mapping or not name:
            return None
        # Try exact match first
        if name in mapping:
            return mapping[name]
        # Try normalized match
        normalized = _normalize_name(name)
        for key, value in mapping.items():
            if _normalize_name(key) == normalized:
                return value
        # Try partial match (for keys containing the name)
        for key, value in mapping.items():
            norm_key = _normalize_name(key)
            if normalized in norm_key or norm_key in normalized:
                return value
        return None
    
    def _resolve_lambda(name: str) -> str | None:
        """Resolve a Lambda ARN by name.
        
        Lambda names in flow JSON files may use:
        - Full folder name: dc-ocfo-queue-wait-time-minutes
        - Base name after prefix strip: queue-wait-time-minutes
        - Function name from JSON: varies
        - Names with UUID suffixes that should be stripped
        
        The lambda_arns dict is keyed by:
        - base_name (after stripping prefixes like dc-ocfo-)
        - original folder name (if different from base_name)
        - function_name from JSON (if available)
        """
        if not lambda_arns or not name:
            return None
        
        # Try exact match first (case-sensitive)
        if name in lambda_arns:
            if debug:
                print(f"[RefResolver] Lambda '{name}' found via exact match")
            return lambda_arns[name]
        
        # Try case-insensitive exact match
        name_lower = name.lower()
        for key, value in lambda_arns.items():
            if key.lower() == name_lower:
                if debug:
                    print(f"[RefResolver] Lambda '{name}' found via case-insensitive match: {key}")
                return value
        
        # Try stripping common prefixes (same logic as LambdaStack._extract_base_name)
        base_name = name
        for prefix in ["dc-ocfo-", "ocfo-", "ocio-", "sc-", "oft-", "ofos-", "ocfo-dc-cdk-dev-", "ocfo-dc-cdk-test-"]:
            if name.lower().startswith(prefix):
                base_name = name[len(prefix):]
                break
        
        # Strip UUID suffixes (handles patterns like -11251ce0-3064-45be-8c6a-0f-381e1e)
        base_name_stripped = re.sub(r"-[0-9a-f]{8,}-[0-9a-f]{4,}-[0-9a-f]{4,}-[0-9a-f]{4,}-[0-9a-f-]+$", "", base_name, flags=re.IGNORECASE)
        
        if base_name_stripped in lambda_arns:
            if debug:
                print(f"[RefResolver] Lambda '{name}' found via base_name: {base_name_stripped}")
            return lambda_arns[base_name_stripped]
        
        if base_name in lambda_arns:
            if debug:
                print(f"[RefResolver] Lambda '{name}' found via base_name (no UUID strip): {base_name}")
            return lambda_arns[base_name]
        
        # Try matching the base_name portion in keys (for partial matches)
        for key, value in lambda_arns.items():
            key_lower = key.lower()
            if base_name_stripped.lower() in key_lower or key_lower in base_name_stripped.lower():
                if debug:
                    print(f"[RefResolver] Lambda '{name}' found via partial match: {key}")
                return value
        
        # Try normalized lookup as last resort
        result = _find_in_mapping(name, lambda_arns)
        if result and debug:
            print(f"[RefResolver] Lambda '{name}' found via normalized match")
        return result
    
    def _resolve_lex(name: str, alias: str = "dev") -> str | None:
        """Resolve a Lex bot alias ARN by name and alias.
        
        Bot names may include environment suffix like '-ocfo-test' which matches
        the folder names in resources/lexbots. The bot_alias_arns dict is keyed
        by folder name, so we try the exact name first.
        """
        if not lex_arns or not name:
            return None
        
        # Try exact name match first (folder name in lexbots)
        if name in lex_arns:
            if debug:
                print(f"[RefResolver] Lex '{name}' found via exact match")
            return lex_arns[name]
        
        # Try "name/alias" format
        key = f"{name}/{alias}"
        if key in lex_arns:
            if debug:
                print(f"[RefResolver] Lex '{name}' found via name/alias format: {key}")
            return lex_arns[key]
        
        # Try case-insensitive match
        name_lower = name.lower()
        for k, v in lex_arns.items():
            if k.lower() == name_lower:
                if debug:
                    print(f"[RefResolver] Lex '{name}' found via case-insensitive match: {k}")
                return v
        
        # Try normalized match (case-insensitive, ignoring special chars)
        normalized = _normalize_name(name)
        for k, v in lex_arns.items():
            if _normalize_name(k) == normalized:
                if debug:
                    print(f"[RefResolver] Lex '{name}' found via normalized match: {k}")
                return v
        
        # Try matching without environment suffix (-ocfo-test, -ocfo-dev, etc.)
        name_without_env = re.sub(r"-ocfo-(test|dev|prod|stage)$", "", name, flags=re.IGNORECASE)
        if name_without_env != name:
            if name_without_env in lex_arns:
                if debug:
                    print(f"[RefResolver] Lex '{name}' found via stripped env suffix: {name_without_env}")
                return lex_arns[name_without_env]
            # Try with suffix added back
            for suffix in ["-ocfo-test", "-ocfo-dev"]:
                candidate = f"{name_without_env}{suffix}"
                if candidate in lex_arns:
                    if debug:
                        print(f"[RefResolver] Lex '{name}' found via env suffix variation: {candidate}")
                    return lex_arns[candidate]
        
        # Try partial match (bot name contained in key or vice versa)
        for k, v in lex_arns.items():
            norm_key = _normalize_name(k)
            if normalized in norm_key or norm_key in normalized:
                if debug:
                    print(f"[RefResolver] Lex '{name}' found via partial match: {k}")
                return v
        
        if debug:
            print(f"[RefResolver] Lex '{name}' NOT FOUND. Available keys: {list(lex_arns.keys())[:10]}...")
        return None
    
    def _resolve_hours(name: str) -> str | None:
        """Resolve an Hours of Operation ARN by name."""
        if not hours_arns or not name:
            return None
        # First try the display name to key mapping
        if name in HOURS_NAME_TO_KEY:
            key = HOURS_NAME_TO_KEY[name]
            if key in hours_arns:
                return hours_arns[key]
        # Try direct lookup
        result = _find_in_mapping(name, hours_arns)
        if result:
            return result
        # Try normalized name variations
        normalized = _normalize_name(name)
        for display_name, key in HOURS_NAME_TO_KEY.items():
            if _normalize_name(display_name) == normalized:
                if key in hours_arns:
                    return hours_arns[key]
        return None
    
    def _resolve_queue(name: str) -> str | None:
        """Resolve a Queue ARN by name.
        
        Queues are stored in queue_arns with:
        - Exact name from JSON 'name' field
        - File-based name (queue_name from filename)
        - Logical name from JSON 'logicalName' field
        """
        if not queue_arns or not name:
            return None
        
        # Try exact match first
        if name in queue_arns:
            if debug:
                print(f"[RefResolver] Queue '{name}' found via exact match")
            return queue_arns[name]
        
        # First try the display name to key mapping
        if name in QUEUE_NAME_TO_KEY:
            key = QUEUE_NAME_TO_KEY[name]
            if key in queue_arns:
                if debug:
                    print(f"[RefResolver] Queue '{name}' found via QUEUE_NAME_TO_KEY: {key}")
                return queue_arns[key]
        
        # Try case-insensitive match
        name_lower = name.lower()
        for key, value in queue_arns.items():
            if key.lower() == name_lower:
                if debug:
                    print(f"[RefResolver] Queue '{name}' found via case-insensitive match: {key}")
                return value
        
        # Try direct lookup via _find_in_mapping
        result = _find_in_mapping(name, queue_arns)
        if result:
            if debug:
                print(f"[RefResolver] Queue '{name}' found via _find_in_mapping")
            return result
        
        # Try normalized name variations
        normalized = _normalize_name(name)
        for display_name, key in QUEUE_NAME_TO_KEY.items():
            if _normalize_name(display_name) == normalized:
                if key in queue_arns:
                    if debug:
                        print(f"[RefResolver] Queue '{name}' found via normalized QUEUE_NAME_TO_KEY: {key}")
                    return queue_arns[key]
        
        if debug:
            print(f"[RefResolver] Queue '{name}' NOT FOUND. Available keys: {list(queue_arns.keys())[:10]}...")
        return None
    
    def _resolve_prompt(name: str) -> str | None:
        """Resolve a Prompt ARN by name."""
        return _find_in_mapping(name, prompt_arns)
    
    def _resolve_flow(name: str) -> str | None:
        """Resolve a Flow ARN by name."""
        return _find_in_mapping(name, flow_arns)
    
    def _resolve_module(name: str) -> str | None:
        """Resolve a Module ARN by name.
        
        Modules are registered with their original names from JSON files
        (e.g., 'OCIO-SD-Emergency-Weather-Module'). The lookup should match
        these exact names or common variations.
        """
        if not module_arns or not name:
            return None
        
        # Try exact match first
        if name in module_arns:
            if debug:
                print(f"[RefResolver] Module '{name}' found via exact match")
            return module_arns[name]
        
        # Try case-insensitive exact match
        name_lower = name.lower()
        for key, value in module_arns.items():
            if key.lower() == name_lower:
                if debug:
                    print(f"[RefResolver] Module '{name}' found via case-insensitive match: {key}")
                return value
        
        # Try with common variations
        # Remove project prefix if present
        for prefix in ["ocio-aws-", "oft-aws-", "ofos-aws-", "otr-aws-"]:
            if name.lower().startswith(prefix):
                stripped = name[len(prefix):]
                if stripped in module_arns:
                    if debug:
                        print(f"[RefResolver] Module '{name}' found via prefix strip: {stripped}")
                    return module_arns[stripped]
        
        # Try generic lookup
        result = _find_in_mapping(name, module_arns)
        if result:
            if debug:
                print(f"[RefResolver] Module '{name}' found via _find_in_mapping")
            return result
        
        # Try mapping common alias patterns
        # e.g., "SD-Emergency-Weather-Module" -> "Emergency-Weather Module" or "emergency"
        for key, arn in module_arns.items():
            key_lower = key.lower()
            # Check for partial matches
            if "broadcast" in name_lower and "broadcast" in key_lower:
                if debug:
                    print(f"[RefResolver] Module '{name}' found via broadcast partial match: {key}")
                return arn
            if "emergency" in name_lower and "emergency" in key_lower:
                if debug:
                    print(f"[RefResolver] Module '{name}' found via emergency partial match: {key}")
                return arn
            if "sms" in name_lower and "sms" in key_lower:
                if debug:
                    print(f"[RefResolver] Module '{name}' found via sms partial match: {key}")
                return arn
            if "zendesk" in name_lower and "zendesk" in key_lower:
                if debug:
                    print(f"[RefResolver] Module '{name}' found via zendesk partial match: {key}")
                return arn
            if "letterid" in name_lower.replace("-", "") and "letterid" in key_lower.replace("-", ""):
                if debug:
                    print(f"[RefResolver] Module '{name}' found via letterid partial match: {key}")
                return arn
            if "reference" in name_lower and "reference" in key_lower:
                if debug:
                    print(f"[RefResolver] Module '{name}' found via reference partial match: {key}")
                return arn
        
        if debug:
            print(f"[RefResolver] Module '{name}' NOT FOUND. Available keys: {list(module_arns.keys())[:10]}...")
        return None
    
    # Track unresolved refs for reporting
    unresolved_refs: list[tuple[str, str]] = []
    
    def _walk(value: Any) -> Any:
        if isinstance(value, dict):
            # Check if this is a Ref placeholder
            ref_type = value.get("Ref")
            name = value.get("name")
            
            if ref_type and name:
                resolved: Optional[str] = None
                
                if ref_type == "LexBotAliasArn":
                    alias = value.get("alias", "dev")
                    resolved = _resolve_lex(name, alias)
                elif ref_type == "LambdaArn":
                    resolved = _resolve_lambda(name)
                elif ref_type == "ConnectHoursId":
                    resolved = _resolve_hours(name)
                elif ref_type == "ConnectQueueId":
                    resolved = _resolve_queue(name)
                elif ref_type == "ConnectPromptId":
                    resolved = _resolve_prompt(name)
                elif ref_type == "ConnectFlowId":
                    resolved = _resolve_flow(name)
                elif ref_type == "FlowModuleId":
                    resolved = _resolve_module(name)
                
                if resolved:
                    return resolved
                
                # If we couldn't resolve, convert to a contact attribute reference
                # This prevents CloudFormation from failing with "Invalid Action type"
                # The attribute reference syntax is valid even if the attribute doesn't exist
                unresolved_refs.append((ref_type, name))
                
                # Use $.Attributes.{name} format which is valid in Connect flow content
                # This allows the flow to deploy but the action will use the attribute value
                safe_name = re.sub(r"[^a-zA-Z0-9_]", "_", name)
                return f"$.Attributes.{safe_name}"
            
            # Not a Ref - recursively walk children
            return {k: _walk(v) for k, v in value.items()}
        
        if isinstance(value, list):
            return [_walk(item) for item in value]
        
        return value
    
    result = _walk(obj)
    
    # Log unresolved refs
    if unresolved_refs:
        print(f"[RefResolver] WARNING: {len(unresolved_refs)} unresolved refs converted to attribute references:")
        for ref_type, name in unresolved_refs[:10]:  # Limit output
            print(f"  - {ref_type}: {name}")
        if len(unresolved_refs) > 10:
            print(f"  ... and {len(unresolved_refs) - 10} more")
    
    return result


def create_ref_resolver_transform(
    project: str,
    environment_name: str,
    lambda_arns: Mapping[str, str] | None = None,
    lex_arns: Mapping[str, str] | None = None,
    hours_arns: Mapping[str, str] | None = None,
    queue_arns: Mapping[str, str] | None = None,
    prompt_arns: Mapping[str, str] | None = None,
    flow_arns: Mapping[str, str] | None = None,
    module_arns: Mapping[str, str] | None = None,
    debug: bool = False,
):
    """
    Create a transform function that can be added to pre_transforms in FlowBuildConfig.
    
    All ARN mappings should contain DIRECT ARN values (CDK tokens or strings),
    NOT SSM parameter paths.
    
    Usage:
        config = FlowBuildConfig(
            ...,
            pre_transforms=[
                create_ref_resolver_transform(
                    project="ocio-aws",
                    environment_name="dev",
                    lambda_arns={"my-lambda": lambda_fn.function_arn},
                    hours_arns={"ccu": hours_ccu.attr_hours_of_operation_arn},
                    ...
                ),
            ],
        )
    
    Args:
        debug: If True, print detailed debug information about ARN lookups
    """
    # Print summary of available ARNs at transform creation time
    print(f"[RefResolver] Transform created with:")
    print(f"  - {len(lambda_arns) if lambda_arns else 0} lambda ARNs")
    print(f"  - {len(lex_arns) if lex_arns else 0} lex ARNs")
    print(f"  - {len(queue_arns) if queue_arns else 0} queue ARNs")
    print(f"  - {len(hours_arns) if hours_arns else 0} hours ARNs")
    print(f"  - {len(module_arns) if module_arns else 0} module ARNs")
    
    def _transform(data: Any) -> Any:
        return resolve_refs(
            data,
            project=project,
            environment_name=environment_name,
            lambda_arns=lambda_arns,
            lex_arns=lex_arns,
            hours_arns=hours_arns,
            queue_arns=queue_arns,
            prompt_arns=prompt_arns,
            flow_arns=flow_arns,
            module_arns=module_arns,
            debug=debug,
        )
    
    return _transform
