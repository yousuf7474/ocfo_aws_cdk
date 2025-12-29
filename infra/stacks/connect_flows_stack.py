"""
Contact Flows Stack for Amazon Connect.

Deploys contact flows from resources/connect/instances/{instance}/flows.
Resolves all SSM parameters at deploy time and handles missing ARNs gracefully.

IMPORTANT: Uses CloudFormation Fn::Sub intrinsic function for deploy-time ARN resolution.
The {{resolve:ssm:...}} syntax only works at the CloudFormation property level, NOT inside
JSON strings. To properly resolve SSM parameters inside the JSON content string, we:
1. Replace ARNs with ${PlaceholderN} variables
2. Build a variable map with SSM parameter references
3. Use Fn.sub() to substitute values at deploy time
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import aws_cdk as cdk
from aws_cdk import Stack, Fn, aws_connect as connect, aws_ssm as ssm

try:
    from ..utils.resource_discovery import (
        discover_connect_instances,
        discover_connect_flows,
        get_instance_folder_for_environment,
        convert_arn_ssm_mappings_to_target,
        RESOURCES_DIR,
    )
    from ..utils.ssm_helpers import ensure_ssm_placeholder
except ImportError:
    from utils.resource_discovery import (  # type: ignore
        discover_connect_instances,
        discover_connect_flows,
        get_instance_folder_for_environment,
        convert_arn_ssm_mappings_to_target,
        RESOURCES_DIR,
    )
    from utils.ssm_helpers import ensure_ssm_placeholder  # type: ignore


# Action types that may not be supported by CloudFormation/CreateContactFlow API
# These will be stripped from flow content and need to be added manually via Console
# Action types that are truly unsupported by the CreateContactFlow API.
# NOTE: Most action types ARE supported. Previous errors were due to invalid ARN 
# references (old account IDs), not the action types themselves.
# Only strip actions that have fundamentally unsupported patterns.
UNSUPPORTED_FLOW_ACTION_TYPES: set[str] = {
    # All standard action types are now properly supported with ARN substitution.
    # This set is intentionally empty - we rely on ARN replacement instead.
}


def _strip_unsupported_flow_actions(content: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """
    Strip actions with unsupported types from flow content.
    
    Returns:
        - Modified flow content with unsupported actions removed
        - List of action types that were stripped
    """
    import copy
    
    if not UNSUPPORTED_FLOW_ACTION_TYPES:
        return content, []
    
    result = copy.deepcopy(content)
    actions = result.get("Actions", [])
    if not isinstance(actions, list):
        return result, []
    
    # Find actions to remove
    actions_to_remove: set[str] = set()
    stripped_types: List[str] = []
    action_by_id: Dict[str, Dict[str, Any]] = {}
    
    for action in actions:
        if isinstance(action, dict):
            action_id = action.get("Identifier", "")
            action_type = action.get("Type", "")
            action_by_id[action_id] = action
            if action_type in UNSUPPORTED_FLOW_ACTION_TYPES:
                actions_to_remove.add(action_id)
                stripped_types.append(action_type)
    
    if not actions_to_remove:
        return result, []
    
    # Build redirect map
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
        
        redirect_map[action_id] = next_action or ""
    
    # Rewire transitions
    for action in actions:
        if not isinstance(action, dict):
            continue
        transitions = action.get("Transitions", {})
        
        if transitions.get("NextAction") in redirect_map:
            transitions["NextAction"] = redirect_map[transitions["NextAction"]]
        
        for error in transitions.get("Errors", []):
            if isinstance(error, dict) and error.get("NextAction") in redirect_map:
                error["NextAction"] = redirect_map[error["NextAction"]]
        
        for cond in transitions.get("Conditions", []):
            if isinstance(cond, dict) and cond.get("NextAction") in redirect_map:
                cond["NextAction"] = redirect_map[cond["NextAction"]]
    
    # Update StartAction if needed
    if result.get("StartAction") in redirect_map:
        result["StartAction"] = redirect_map[result["StartAction"]]
    
    # Remove stripped actions
    result["Actions"] = [a for a in actions if a.get("Identifier") not in actions_to_remove]
    
    # Clean up metadata
    metadata = result.get("Metadata", {})
    action_metadata = metadata.get("ActionMetadata", {})
    if isinstance(action_metadata, dict):
        for action_id in actions_to_remove:
            action_metadata.pop(action_id, None)
    
    return result, stripped_types


def _normalize_ref(ref_obj: Any) -> Optional[Tuple[str, str, Optional[str]]]:
    """
    Normalize a Ref object to (ref_type, name, alias).
    Returns None if not a ref object.
    """
    if not isinstance(ref_obj, dict):
        return None
    ref_type = ref_obj.get("Ref")
    if not ref_type:
        return None
    name = ref_obj.get("name", "")
    alias = ref_obj.get("alias")
    return (ref_type, name, alias)


def _safe_logical_id(name: str) -> str:
    """Create a safe logical ID from a name."""
    # Remove non-alphanumeric characters
    safe = re.sub(r"[^a-zA-Z0-9]", "", name)
    # Ensure it starts with a letter
    if safe and not safe[0].isalpha():
        safe = "F" + safe
    return safe or "Flow"


class ConnectFlowsStack(Stack):
    """
    Deploys Contact Flows from resources/connect for the appropriate instance.
    
    Maps instance folders:
    - ocio-aws-test -> ocio-aws-dev (when environment is dev)
    - ocio-aws-prod -> ocio-aws-prod (when environment is prod)
    
    Resolves SSM parameters and references at deploy time:
    - {Ref: ConnectQueueId, name: "QueueName"} -> SSM lookup
    - {Ref: ConnectModuleId, name: "ModuleName"} -> SSM lookup
    - {Ref: ConnectFlowId, name: "FlowName"} -> SSM lookup
    - {Ref: ConnectHoursId, name: "HoursName"} -> SSM lookup
    - {Ref: LexBotAliasArn, name: "BotName", alias: "AliasName"} -> SSM lookup
    - {Ref: LambdaArn, name: "FunctionName"} -> SSM lookup
    - Hardcoded ARNs -> replaced with SSM references via arn_ssm_mappings.json
    """

    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        domain: str,
        connect_instance_arn_ssm_param: str,
        connect_instance_id_ssm_param: str | None = None,
        # SSM parameter maps from other stacks
        hours_params: Dict[str, str] | None = None,
        queue_params: Dict[str, str] | None = None,
        module_params: Dict[str, str] | None = None,
        lambda_params_by_name: Dict[str, str] | None = None,
        lex_arn_params: Dict[str, str] | None = None,
        lex_attribute_params: Dict[str, str] | None = None,
        lex_ssm_by_bot: Dict[str, str] | None = None,  # bot_folder_name -> SSM path
        inqueue_param: str | None = None,
        prompt_params: Dict[str, str] | None = None,
        flow_whitelist: List[str] | None = None,  # If provided, only deploy these flows
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self._project = project
        self._environment_name = environment_name
        self._domain = domain
        
        # Load and convert ARN->SSM mappings to target project/environment format
        self._arn_ssm_mappings = convert_arn_ssm_mappings_to_target(project, environment_name)
        print(f"[ConnectFlowsStack] Loaded {len(self._arn_ssm_mappings)} ARN->SSM mappings")
        
        # Store SSM param maps
        self._hours_params = hours_params or {}
        self._queue_params = queue_params or {}
        self._module_params = module_params or {}
        self._lambda_params = lambda_params_by_name or {}
        self._lex_params = lex_arn_params or {}
        self._lex_attr_params = lex_attribute_params or {}
        self._lex_ssm_by_bot = lex_ssm_by_bot or {}  # bot_folder_name -> SSM path for direct name lookups
        self._inqueue_param = inqueue_param or ""
        self._prompt_params = prompt_params or {}

        # Look up Connect Instance ARN
        instance_arn = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "InstanceArnParam",
            parameter_name=connect_instance_arn_ssm_param,
            simple_name=False,
        ).string_value

        # Find the instance folder for this domain/environment
        instance_folder = get_instance_folder_for_environment(domain, environment_name)
        
        # Discover Connect instances
        instances = discover_connect_instances()
        target_instance = None
        for inst in instances:
            if inst.folder_name == instance_folder:
                target_instance = inst
                break
        
        if not target_instance:
            print(f"[ConnectFlowsStack] No instance folder found for {domain}/{environment_name} (expected: {instance_folder})")
            print(f"[ConnectFlowsStack] Available instances: {[i.folder_name for i in instances]}")
            return

        # Discover and deploy flows
        flows = discover_connect_flows(target_instance)
        if not flows:
            print(f"[ConnectFlowsStack] No flows found in {target_instance.flows_path}")
            return

        print(f"[ConnectFlowsStack] Deploying {len(flows)} flows from {target_instance.folder_name}")

        # Track deployed flows for cross-referencing
        self.flow_params: Dict[str, ssm.StringParameter] = {}
        
        # =====================================================================
        # Pre-create SSM placeholders for flows/views that will be deployed
        # This prevents circular dependency issues when flows reference each other
        # CloudFormation resolves {{resolve:ssm:...}} at changeset creation time,
        # so SSM parameters must exist before the changeset is created.
        # =====================================================================
        placeholder_count = 0
        for flow_data in flows:
            flow_name = flow_data.get("name") or flow_data.get("logicalName") or ""
            if not flow_name:
                continue
            if flow_whitelist and flow_name not in flow_whitelist:
                continue
            safe_name = re.sub(r"[^a-zA-Z0-9-]", "-", flow_name).lower()
            ssm_path = f"/connect/{project}/{environment_name}/flow/{safe_name}/arn"
            try:
                ensure_ssm_placeholder(
                    ssm_path,
                    placeholder_value="PLACEHOLDER-WILL-BE-REPLACED-BY-STACK",
                    description=f"Placeholder for flow {flow_name}"
                )
                placeholder_count += 1
            except Exception:
                pass  # Ignore errors - parameter may already exist
        
        # Also create placeholders for views from arn_ssm_mappings
        for arn, ssm_path in self._arn_ssm_mappings.items():
            if "/views/" in ssm_path:
                try:
                    ensure_ssm_placeholder(
                        ssm_path,
                        placeholder_value="PLACEHOLDER-WILL-BE-REPLACED-BY-STACK",
                        description=f"Placeholder for view"
                    )
                    placeholder_count += 1
                except Exception:
                    pass
        
        if placeholder_count > 0:
            print(f"[ConnectFlowsStack] Created {placeholder_count} SSM placeholders for flows/views")
        
        # Sort flows to deploy dependencies first (in-queue, whisper, popup flows before main flows)
        def _flow_priority(flow: Dict[str, Any]) -> int:
            name = (flow.get("logicalName") or flow.get("name") or "").lower()
            flow_type = (flow.get("type") or "").upper()
            # Customer queue flows first
            if flow_type == "CUSTOMER_QUEUE" or "customer-queue" in name or "inqueue" in name:
                return 0
            # Whisper flows
            if "whisper" in name:
                return 1
            # Popup/helper flows
            if "popup" in name or "ticketdetails" in name:
                return 2
            # Survey flows
            if "survey" in name:
                return 3
            # Status check flows
            if "statuscheck" in name or "status-check" in name:
                return 4
            # Main flows last
            return 10
        
        sorted_flows = sorted(flows, key=_flow_priority)
        
        for flow_data in sorted_flows:
            flow_name = flow_data.get("name") or flow_data.get("logicalName") or ""
            if not flow_name:
                continue
            
            # Check whitelist
            if flow_whitelist and flow_name not in flow_whitelist:
                continue
            
            try:
                self._deploy_flow(
                    flow_data=flow_data,
                    instance_arn=instance_arn,
                    instance_folder=target_instance.folder_name,
                )
            except Exception as e:
                print(f"[ConnectFlowsStack] Warning: Failed to deploy {flow_name}: {e}")

    def _get_ssm_path_for_ref(
        self,
        ref_obj: Dict[str, Any],
        instance_folder: str,
    ) -> Optional[str]:
        """
        Get SSM parameter path for a Ref object.
        Returns the SSM path or None if not found (use attribute fallback).
        """
        ref_type = ref_obj.get("Ref", "")
        name = ref_obj.get("name", "")
        alias = ref_obj.get("alias")
        
        # Normalize name for SSM lookup
        safe_name = re.sub(r"[^a-zA-Z0-9-]", "-", name).lower()
        
        if ref_type == "ConnectQueueId":
            if self._queue_params.get(name):
                return self._queue_params[name]
            for key, param in self._queue_params.items():
                if safe_name in key.lower() or key.lower() in safe_name:
                    return param
            return None
        
        elif ref_type == "ConnectModuleId":
            if self._module_params.get(name):
                return f"{self._module_params[name]}/id"
            for key, param in self._module_params.items():
                if safe_name in key.lower() or key.lower() in safe_name:
                    return f"{param}/id"
            return None
        
        elif ref_type == "ConnectFlowId":
            # First check if flow is already deployed (in flow_params)
            for key, param in self.flow_params.items():
                if safe_name in key.lower() or key.lower() in safe_name:
                    return param.parameter_name
            
            # If not found, construct SSM path directly (flow may be deployed later in same stack)
            # This handles intra-stack flow references where the referenced flow hasn't been processed yet
            flow_ssm_path = f"/connect/{self._project}/{self._environment_name}/flow/{safe_name}/arn"
            print(f"[ConnectFlowsStack] Flow '{name}' not yet deployed, using constructed path: {flow_ssm_path}")
            return flow_ssm_path
        
        elif ref_type == "ConnectHoursId":
            if self._hours_params.get(name):
                return self._hours_params[name]
            for key, param in self._hours_params.items():
                if safe_name in key.lower() or key.lower() in safe_name:
                    return param
            return None
        
        elif ref_type == "LexBotAliasArn":
            if name in self._lex_ssm_by_bot:
                return self._lex_ssm_by_bot[name]
            
            name_lower = name.lower()
            for bot_folder, ssm_path in self._lex_ssm_by_bot.items():
                if bot_folder.lower() == name_lower:
                    return ssm_path
            
            for bot_folder, ssm_path in self._lex_ssm_by_bot.items():
                if safe_name in bot_folder.lower() or bot_folder.lower() in safe_name:
                    return ssm_path
            
            alias_name = alias or "default"
            lex_key = f"lex_{safe_name}_{alias_name}"
            if self._lex_params.get(lex_key):
                return self._lex_params[lex_key]
            
            # Fall back to constructing SSM path directly
            ssm_path = f"/connect/{self._project}/{self._environment_name}/lex/{safe_name}/aliases/{alias_name}/arn"
            print(f"[ConnectFlowsStack] WARNING: Lex bot '{name}' not found in mappings, using constructed path: {ssm_path}")
            return ssm_path
        
        elif ref_type == "LambdaArn":
            if self._lambda_params.get(name):
                return self._lambda_params[name]
            
            for key, param in self._lambda_params.items():
                if safe_name in key.lower() or key.lower() in safe_name:
                    return param
                key_parts = key.lower().replace("-", " ").split()
                name_parts = safe_name.replace("-", " ").split()
                matching_parts = sum(1 for part in key_parts if part in name_parts or any(part in np for np in name_parts))
                if matching_parts >= 2:
                    return param
            
            # Fall back to constructing SSM path directly
            normalized_name = re.sub(r"[^a-zA-Z0-9-]", "-", name).lower()
            ssm_path = f"/connect/{self._project}/{self._environment_name}/lambda/{normalized_name}/arn"
            print(f"[ConnectFlowsStack] WARNING: Lambda '{name}' not found in params, using constructed path: {ssm_path}")
            return ssm_path
        
        return None

    def _collect_ssm_replacements(
        self,
        obj: Any,
        instance_folder: str,
        replacements: Dict[str, str],
        counter: List[int],
    ) -> Any:
        """
        Recursively collect SSM parameter replacements and replace values with placeholders.
        
        CloudFormation's {{resolve:ssm:...}} syntax only works at the property level,
        NOT inside JSON strings. To properly resolve SSM parameters at deploy time inside
        the contact flow JSON content, we:
        1. Replace ARNs/refs with ${VarN} placeholders
        2. Build a mapping of VarN -> SSM parameter path
        3. Later use Fn.sub() to substitute values at deploy time
        
        Args:
            obj: The object to process
            instance_folder: The Connect instance folder name
            replacements: Dict to collect placeholder -> SSM path mappings
            counter: List with single int to generate unique placeholder names
        
        Returns:
            The object with ARNs/refs replaced by ${VarN} placeholders
        """
        if isinstance(obj, dict):
            # Check if this is a Ref object
            if "Ref" in obj and "name" in obj:
                ssm_path = self._get_ssm_path_for_ref(obj, instance_folder)
                if ssm_path:
                    # Use alphanumeric placeholder that won't break JSON
                    var_name = f"SsmRef{counter[0]}"
                    counter[0] += 1
                    replacements[var_name] = ssm_path
                    return f"${{{var_name}}}"
                else:
                    # Fallback to attribute reference (these don't need SSM lookup)
                    name = obj.get("name", "")
                    return f"$.Attributes.{name.replace('-', '_')}"
            
            # Recursively process dict
            return {k: self._collect_ssm_replacements(v, instance_folder, replacements, counter) for k, v in obj.items()}
        
        elif isinstance(obj, list):
            return [self._collect_ssm_replacements(item, instance_folder, replacements, counter) for item in obj]
        
        elif isinstance(obj, str):
            # Check for hardcoded ARNs that should be replaced
            if obj.startswith("arn:aws:"):
                if obj in self._arn_ssm_mappings:
                    ssm_path = self._arn_ssm_mappings[obj]
                    var_name = f"SsmArn{counter[0]}"
                    counter[0] += 1
                    replacements[var_name] = ssm_path
                    return f"${{{var_name}}}"
            
            # Replace renamed intent names to match CDK-deployed Lex bots
            if obj == "QNAIntent":
                return "FAQIntent"
            
            return obj
        
        return obj

    def _strip_empty_arrays(self, obj: Any) -> Any:
        """
        Remove empty arrays from flow content to avoid CloudFormation validation errors.
        CloudFormation pattern .*\S.* requires non-whitespace content.
        """
        if isinstance(obj, dict):
            result = {}
            for k, v in obj.items():
                # Skip empty arrays (e.g. dynamicParams: [])
                if isinstance(v, list) and len(v) == 0:
                    continue
                result[k] = self._strip_empty_arrays(v)
            return result
        if isinstance(obj, list):
            return [self._strip_empty_arrays(v) for v in obj]
        return obj

    def _deploy_flow(
        self,
        flow_data: Dict[str, Any],
        instance_arn: str,
        instance_folder: str,
    ) -> None:
        """
        Deploy a single contact flow with proper deploy-time SSM resolution.
        
        Uses CloudFormation Fn::Sub intrinsic function to substitute SSM parameter
        values at deploy time (not synth time). This is necessary because
        {{resolve:ssm:...}} syntax only works at the CloudFormation property level,
        NOT inside JSON strings.
        
        Leverages the 'dependencies' section of flow JSON to understand what
        resources the flow requires (queues, prompts, modules, lexBots, lambdas, hours).
        """
        flow_name = flow_data.get("name") or flow_data.get("logicalName") or ""
        flow_type = (flow_data.get("type") or "CONTACT_FLOW").upper()
        description = flow_data.get("description") or f"Deployed from {flow_data.get('_source_file', 'unknown')}"
        
        # Process dependencies from the flow's dependencies section
        # This allows us to construct SSM paths for declared dependencies
        deps = flow_data.get("dependencies", {})
        if deps and any(deps.values()):
            dep_summary = []
            
            # Register module dependencies - construct SSM paths
            for mod_name in (deps.get("modules") or []):
                safe_mod = re.sub(r"[^a-zA-Z0-9-]", "-", mod_name).lower()
                mod_ssm_path = f"/connect/{self._project}/{self._environment_name}/module/{safe_mod}"
                if mod_name not in self._module_params:
                    self._module_params[mod_name] = mod_ssm_path
                dep_summary.append(f"mod:{mod_name}")
            
            # Register lambda dependencies
            for lambda_name in (deps.get("lambdas") or []):
                safe_lambda = re.sub(r"[^a-zA-Z0-9-]", "-", lambda_name).lower()
                lambda_ssm_path = f"/connect/{self._project}/{self._environment_name}/lambda/{safe_lambda}/arn"
                if lambda_name not in self._lambda_params:
                    self._lambda_params[lambda_name] = lambda_ssm_path
                dep_summary.append(f"lambda:{lambda_name[:20]}")
            
            # Register lexBot dependencies
            for lex_dep in (deps.get("lexBots") or []):
                if isinstance(lex_dep, dict):
                    bot_name = lex_dep.get("name", "")
                    alias = lex_dep.get("alias", "default")
                else:
                    bot_name = str(lex_dep)
                    alias = "default"
                if bot_name and bot_name not in self._lex_ssm_by_bot:
                    safe_bot = re.sub(r"[^a-zA-Z0-9-]", "-", bot_name).lower()
                    lex_ssm_path = f"/connect/{self._project}/{self._environment_name}/lex/{safe_bot}/aliases/{alias}/arn"
                    self._lex_ssm_by_bot[bot_name] = lex_ssm_path
                dep_summary.append(f"lex:{bot_name[:15]}")
            
            # Register queue dependencies
            for queue_name in (deps.get("queues") or []):
                safe_queue = re.sub(r"[^a-zA-Z0-9-]", "-", queue_name).lower()
                queue_ssm_path = f"/connect/{self._project}/{self._environment_name}/queue/{safe_queue}/arn"
                if queue_name not in self._queue_params:
                    self._queue_params[queue_name] = queue_ssm_path
                dep_summary.append(f"q:{queue_name[:15]}")
            
            # Register hours dependencies
            for hours_name in (deps.get("hours") or []):
                safe_hours = re.sub(r"[^a-zA-Z0-9-]", "-", hours_name).lower()
                hours_ssm_path = f"/connect/{self._project}/{self._environment_name}/hours/{safe_hours}/id"
                if hours_name not in self._hours_params:
                    self._hours_params[hours_name] = hours_ssm_path
            
            if dep_summary:
                print(f"[ConnectFlowsStack] {flow_name}: registered {len(dep_summary)} dependencies")
        
        # Get the flow content
        content = flow_data.get("content")
        if not content:
            print(f"[ConnectFlowsStack] Skipping {flow_name} - no content found")
            return
        
        # Collect SSM replacements - this replaces ARNs with ${VarN} placeholders
        # and builds a mapping of VarN -> SSM parameter path
        ssm_replacements: Dict[str, str] = {}
        counter: List[int] = [0]  # Use list to allow mutation in recursive calls
        transformed_content = self._collect_ssm_replacements(
            content, instance_folder, ssm_replacements, counter
        )
        
        # Strip unsupported action types (these need to be added manually via Console)
        transformed_content, stripped_actions = _strip_unsupported_flow_actions(transformed_content)
        if stripped_actions:
            action_summary = {}
            for a in stripped_actions:
                action_summary[a] = action_summary.get(a, 0) + 1
            summary_str = ", ".join(f"{k}({v})" for k, v in action_summary.items())
            print(f"[ConnectFlowsStack] WARNING: Stripped unsupported actions from {flow_name}: {summary_str}")
            print(f"[ConnectFlowsStack]    -> Flow will deploy but these actions need manual re-addition via Console")
        
        # Strip empty arrays to avoid CloudFormation validation errors
        transformed_content = self._strip_empty_arrays(transformed_content)
        
        # Create logical ID
        logical_id = _safe_logical_id(flow_name)
        
        # Create the contact flow
        # Use project-prefixed name to avoid conflicts with existing resources
        display_name = f"{self._project}-{flow_name}"
        
        try:
            # Convert transformed content to JSON string with ${VarN} placeholders
            content_json = json.dumps(transformed_content)
            
            # If we have SSM replacements, use Fn.sub() for deploy-time resolution
            if ssm_replacements:
                # Build the substitution map: VarN -> SSM dynamic reference
                # Fn.sub() will resolve these at deploy time
                sub_map: Dict[str, str] = {}
                for var_name, ssm_path in ssm_replacements.items():
                    # Use {{resolve:ssm:path}} which Fn.sub will substitute at deploy time
                    sub_map[var_name] = f"{{{{resolve:ssm:{ssm_path}}}}}"
                
                # Use Fn.sub to substitute the placeholders at deploy time
                final_content = Fn.sub(content_json, sub_map)
                print(f"[ConnectFlowsStack] {flow_name}: Using Fn.sub with {len(ssm_replacements)} SSM replacements for deploy-time resolution")
            else:
                # No SSM replacements needed - use JSON directly
                final_content = content_json
            
            flow = connect.CfnContactFlow(
                self,
                f"{logical_id}Flow",
                instance_arn=instance_arn,
                name=display_name,
                description=description[:500] if description else "",
                state="ACTIVE",
                type=flow_type,
                content=final_content,
            )
            
            # Publish SSM parameter for this flow
            safe_name = re.sub(r"[^a-zA-Z0-9-]", "-", flow_name).lower()
            param_path = f"/connect/{self._project}/{self._environment_name}/flow/{safe_name}/arn"
            
            param = ssm.StringParameter(
                self,
                f"{logical_id}ArnParam",
                parameter_name=param_path,
                string_value=flow.attr_contact_flow_arn,
                description=f"ARN for {flow_name}",
            )
            
            self.flow_params[flow_name] = param
            print(f"[ConnectFlowsStack] Deployed: {flow_name} -> {param_path}")
            
        except Exception as e:
            print(f"[ConnectFlowsStack] Error deploying {flow_name}: {e}")
            raise

