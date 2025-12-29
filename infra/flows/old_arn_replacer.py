"""Replace hardcoded ARNs from old accounts with placeholder values.

Flow files exported from old Connect instances contain hardcoded ARNs that
reference resources in those accounts. When deploying to a new account,
these ARNs must be replaced with either:
1. New ARNs from the target account (via CDK construct tokens)
2. Contact attribute references ($.Attributes.X) for runtime resolution
3. Stripped entirely if the resource doesn't exist in target

This module replaces unresolved old ARNs with contact attribute references
to prevent CloudFormation from failing during deployment.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Mapping, Set


# Known old account IDs whose ARNs need replacement
OLD_ACCOUNT_IDS: Set[str] = {
    "538393771272",  # Old us-east-1 account
    "647132523552",  # Old test account  
    "648867426675",  # Old us-west-2 account
}

# Old Connect instance IDs that should be replaced
OLD_INSTANCE_IDS: Set[str] = {
    "bcc47b53-ac2d-417e-9222-61ccfa515875",  # Old us-east-1 instance
    "1db2c54e-ded6-4806-9dde-bb207f151025",  # Old us-west-2 instance
}


def _is_old_arn(value: str) -> bool:
    """Check if a string is an ARN from an old account/instance."""
    if not value.startswith("arn:aws:"):
        return False
    
    # Check account ID
    for old_account in OLD_ACCOUNT_IDS:
        if f":{old_account}:" in value:
            return True
    
    # Check instance ID
    for old_instance in OLD_INSTANCE_IDS:
        if old_instance in value:
            return True
    
    return False


def _arn_to_attribute_ref(arn: str) -> str:
    """
    Convert an old ARN to a contact attribute reference.
    
    This creates a $.Attributes.X reference that the flow can use
    to look up the value at runtime.
    """
    # Extract the resource type and ID from the ARN
    # ARN format: arn:aws:service:region:account:resource/id
    
    # Try to extract a meaningful name from the ARN
    parts = arn.split("/")
    if len(parts) >= 2:
        resource_id = parts[-1]
        # Remove version suffix like :$LATEST
        if ":" in resource_id:
            resource_id = resource_id.split(":")[0]
        # Try to identify the resource type
        if "/queue/" in arn:
            attr_name = f"Queue_{resource_id[:8]}"
        elif "/contact-flow/" in arn:
            attr_name = f"Flow_{resource_id[:8]}"
        elif "/flow-module/" in arn:
            attr_name = f"Module_{resource_id[:8]}"
        elif "/prompt/" in arn:
            attr_name = f"Prompt_{resource_id[:8]}"
        elif "/operating-hours/" in arn:
            attr_name = f"Hours_{resource_id[:8]}"
        elif "/view/" in arn:
            attr_name = f"View_{resource_id[:8]}"
        elif "bot-alias" in arn:
            attr_name = f"LexBot_{resource_id[:8]}"
        elif "function:" in arn:
            # Lambda ARN format: arn:aws:lambda:region:account:function:name
            func_name = arn.split("function:")[-1].split(":")[0]
            safe_name = re.sub(r"[^a-zA-Z0-9]", "_", func_name)
            attr_name = f"Lambda_{safe_name}"
        else:
            attr_name = f"OldArn_{resource_id[:8]}"
    else:
        # Fallback - use hash of ARN
        attr_name = f"OldArn_{hash(arn) % 100000}"
    
    # Make attribute name safe
    safe_attr = re.sub(r"[^a-zA-Z0-9_]", "_", attr_name)
    return f"$.Attributes.{safe_attr}"


def replace_old_arns(
    obj: Any,
    *,
    arn_mapping: Mapping[str, str] | None = None,
) -> Any:
    """
    Walk the flow content and replace old account ARNs.
    
    First tries to find a replacement in arn_mapping. If not found,
    converts the old ARN to a contact attribute reference.
    
    Args:
        obj: Flow content to process
        arn_mapping: Optional mapping of old ARN -> new ARN or attribute ref
        
    Returns:
        Flow content with old ARNs replaced
    """
    replaced_count = 0
    
    def _walk(value: Any) -> Any:
        nonlocal replaced_count
        
        if isinstance(value, dict):
            return {k: _walk(v) for k, v in value.items()}
        
        if isinstance(value, list):
            return [_walk(item) for item in value]
        
        if isinstance(value, str) and _is_old_arn(value):
            # Try to find in mapping first
            if arn_mapping and value in arn_mapping:
                replaced_count += 1
                return arn_mapping[value]
            
            # Convert to attribute reference
            replaced_count += 1
            return _arn_to_attribute_ref(value)
        
        return value
    
    result = _walk(obj)
    
    if replaced_count > 0:
        print(f"[OldArnReplacer] Replaced {replaced_count} old ARNs with attribute references")
    
    return result


def create_old_arn_replacer_transform(
    arn_mapping: Mapping[str, str] | None = None,
):
    """
    Create a transform function that replaces old account ARNs.
    
    Usage:
        config = FlowBuildConfig(
            ...,
            pre_transforms=[
                create_old_arn_replacer_transform(arn_mapping),
            ],
        )
    """
    def _transform(data: Any) -> Any:
        return replace_old_arns(data, arn_mapping=arn_mapping)
    
    return _transform

