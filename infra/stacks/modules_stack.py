"""
Modules Stack for Amazon Connect.

Creates contact flow modules from:
1. Discovered modules in resources/connect/instances/{instance}/modules/
2. Provided template objects for broadcast, emergency, etc.

Modules that use dynamic actions (InvokeLambdaFunction, ConnectParticipantWithLexBot,
UpdateContactAttributes, etc.) use Contact Attributes ($.Attributes.XXX) for dynamic values.
The calling Contact Flow must set these attributes before invoking the module.

This is the standard pattern for reusable modules in AWS Connect.

Uses CloudFormation Fn::Sub for deploy-time ARN resolution via SSM parameters.
The {{resolve:ssm:...}} syntax only works at the CloudFormation property level,
NOT inside JSON strings. To properly resolve SSM parameters at deploy time inside
the module JSON content, we use Fn.sub() with placeholder variables.
"""
from __future__ import annotations

import copy
import json
import os
import re
from typing import Any, Dict, List, Tuple

import aws_cdk as cdk
from aws_cdk import (
    Stack,
    Fn,
    aws_connect as connect,
)

try:
    from ..utils.resource_discovery import (
        get_instance_folder_for_environment,
        load_arn_ssm_mappings,
        convert_arn_ssm_mappings_to_target,
        RESOURCES_DIR,
    )
except ImportError:
    from utils.resource_discovery import (  # type: ignore
        get_instance_folder_for_environment,
        load_arn_ssm_mappings,
        convert_arn_ssm_mappings_to_target,
        RESOURCES_DIR,
    )


# Actions that are NOT valid in Contact Flow Modules and must be STRIPPED
# These actions only work in Contact Flows, not in Modules.
# The module will be deployed without these actions, and users must add them
# manually via the Connect Console if needed.
#
# Reference: https://docs.aws.amazon.com/connect/latest/APIReference/flow-language-actions.html
# These action types are NOT supported in Contact Flow Modules:
# - InvokeLambdaFunction: Lambda invocations are not allowed in modules
# - ConnectParticipantWithLexBot: Lex bot integration is not allowed in modules
# - UpdateContactAttributes: Attribute updates are not allowed in modules
UNSUPPORTED_MODULE_ACTIONS = {
    "InvokeLambdaFunction",
    "ConnectParticipantWithLexBot",
    "UpdateContactAttributes",
}

# Actions that are valid in both flows and modules
PASSTHROUGH_MODULE_ACTIONS = {
    "TransferContactToQueue",
    "TransferToPhoneNumber",
    "TransferToFlow",
    "DisconnectParticipant",
    "EndFlowModuleExecution",
    "MessageParticipant",
    "GetParticipantInput",
    "Compare",
    "Loop",
    "UpdateFlowLoggingBehavior",
}


def _strip_unsupported_module_actions(template: Dict[str, Any]) -> tuple[Dict[str, Any], List[str]]:
    """
    Strip unsupported action types from module content.
    
    Actions like InvokeLambdaFunction, UpdateContactAttributes, ConnectParticipantWithLexBot
    are NOT valid in Contact Flow Modules. These must be stripped from the module content
    and rewired to bypass the removed actions.
    
    Returns:
        - Modified template with unsupported actions removed
        - List of action types that were stripped
    """
    result = copy.deepcopy(template)
    content = result.get("content", result)
    actions = content.get("Actions", []) or []
    
    if not actions:
        return result, []
    
    # Build action lookup and find actions to remove
    action_by_id: Dict[str, Dict[str, Any]] = {}
    actions_to_remove: set = set()
    stripped_types: List[str] = []
    
    for action in actions:
        if isinstance(action, dict):
            action_id = action.get("Identifier", "")
            action_type = action.get("Type", "")
            action_by_id[action_id] = action
            if action_type in UNSUPPORTED_MODULE_ACTIONS:
                actions_to_remove.add(action_id)
                stripped_types.append(action_type)
    
    if not actions_to_remove:
        return result, []
    
    # Build redirect map: removed_action_id -> target_action_id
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
        
        # If we end up with no valid target, use EndFlowModuleExecution
        if not next_action or next_action in actions_to_remove:
            # Find an EndFlowModuleExecution action
            for a in actions:
                if isinstance(a, dict) and a.get("Type") == "EndFlowModuleExecution":
                    next_action = a.get("Identifier")
                    break
        
        redirect_map[action_id] = next_action or "EndModule"
    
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
    if content.get("StartAction") in redirect_map:
        content["StartAction"] = redirect_map[content["StartAction"]]
    
    # Remove the unsupported actions
    content["Actions"] = [a for a in actions if a.get("Identifier") not in actions_to_remove]
    
    # Clean up ActionMetadata
    metadata = content.get("Metadata", {})
    action_metadata = metadata.get("ActionMetadata", {})
    if isinstance(action_metadata, dict):
        for action_id in actions_to_remove:
            action_metadata.pop(action_id, None)
    
    return result, stripped_types


def _has_unsupported_actions(template: Dict[str, Any]) -> List[str]:
    """
    Check if a module template contains unsupported action types.
    Returns list of unsupported action types found.
    """
    content = template.get("content", template)
    actions = content.get("Actions", []) or []
    found = []
    for action in actions:
        if isinstance(action, dict):
            action_type = action.get("Type")
            if action_type in UNSUPPORTED_MODULE_ACTIONS:
                found.append(action_type)
    return found


class ModulesStack(Stack):
    """
    Creates contact flow modules for a Connect instance.
    
    Discovers modules from resources/connect/instances/{instance}/modules/ folder
    and creates them with proper SSM parameter substitutions.
    
    IMPORTANT: Unsupported actions are automatically STRIPPED from module content:
    - InvokeLambdaFunction (not valid in modules)
    - UpdateContactAttributes (not valid in modules)  
    - ConnectParticipantWithLexBot (not valid in modules)
    
    The module will deploy successfully, but these actions need to be manually
    re-added via the Connect Console after deployment.
    
    Reference: https://docs.aws.amazon.com/connect/latest/APIReference/flow-language-actions.html
    """
    
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn: str,
        broadcast_module_template: Dict[str, Any],
        emergency_module_template: Dict[str, Any],
        lambda_arns_by_name: Dict[str, str] | None = None,
        queue_arns: Dict[str, str] | None = None,
        extra_modules: Dict[str, Dict[str, Any]] | None = None,
        lex_attribute_params: Dict[str, str] | None = None,
        instance_folder: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self._project = project
        self._environment_name = environment_name
        # Load ARN mappings for replacing hardcoded ARNs with new ARNs
        self._arn_ssm_mappings = convert_arn_ssm_mappings_to_target(project, environment_name)
        print(f"[ModulesStack] Loaded {len(self._arn_ssm_mappings)} ARN mappings")

        instance_arn = connect_instance_arn

        # Determine instance folder
        if not instance_folder:
            domain = project.split("-")[0] if "-" in project else project
            instance_folder = get_instance_folder_for_environment(domain, environment_name)

        # Load discovered modules from resources
        discovered_modules = self._load_discovered_modules(instance_folder)
        print(f"[ModulesStack] Discovered modules from {instance_folder}: {list(discovered_modules.keys())}")

        # Track module ARNs directly - no SSM parameters
        self.module_arns: Dict[str, str] = {}
        self.module_ids: Dict[str, str] = {}

        def _register_module(module_name: str, arn: str, module_id: str) -> None:
            self.module_arns[module_name] = arn
            self.module_ids[module_name] = module_id

        def _inject_lambda_params(obj: Dict[str, Any], ssm_replacements: Dict[str, str]) -> Dict[str, Any]:
            """Replace Lambda ARNs with ${VarN} placeholders and collect SSM mappings."""
            if not lambda_arns_by_name:
                return obj
            
            def _normalize_attribute_to_lambda_name(attr_name: str) -> str:
                """
                Convert Connect attribute name to Lambda base name.
                Examples:
                - SD-SMS-Lambda -> sms-lambda
                - SD-TicketCreation-Lambda -> zendesk-ticket-creation-lambda
                """
                # Remove common prefixes (SD-, OFT-, OCIO-, etc.)
                name = attr_name
                for prefix in ["SD-", "OFT-", "OCIO-", "OFOS-"]:
                    if name.startswith(prefix):
                        name = name[len(prefix):]
                        break
                
                # Remove "Lambda" suffix if present
                if name.endswith("-Lambda") or name.endswith("Lambda"):
                    name = re.sub(r"-?Lambda$", "", name)
                
                # Convert to lowercase and replace CamelCase with dashes
                # e.g., "TicketCreation" -> "ticket-creation"
                name = re.sub(r'([a-z])([A-Z])', r'\1-\2', name)
                name = name.lower()
                
                # Common mappings
                mappings = {
                    "sms": "sms-lambda",
                    "ticket-creation": "zendesk-ticket-creation-lambda",
                    "ticketcreation": "zendesk-ticket-creation-lambda",
                    "ticket-status": "zendesk-ticket-status-check-lambda",
                    "ticketstatus": "zendesk-ticket-status-check-lambda",
                }
                
                # Check exact match first
                if name in mappings:
                    return mappings[name]
                
                # Check partial matches
                for key, mapped in mappings.items():
                    if key in name or name in key:
                        return mapped
                
                return name
            
            def _walk(o: Any, ssm_replacements: Dict[str, str]) -> Any:
                if isinstance(o, dict):
                    if "Parameters" in o and isinstance(o["Parameters"], dict):
                        params = o["Parameters"]
                        if "LambdaFunctionARN" in params and isinstance(params["LambdaFunctionARN"], str):
                            val = params["LambdaFunctionARN"]
                            
                            # Handle $.Attributes.XXX pattern (Connect flow expression)
                            if val.startswith("$.Attributes."):
                                attr_name = val.replace("$.Attributes.", "")
                                lambda_base_name = _normalize_attribute_to_lambda_name(attr_name)
                                
                                # Look up in lambda_arns_by_name (values are already SSM parameter name strings)
                                param_name = lambda_arns_by_name.get(lambda_base_name)
                                if param_name:
                                    var_name = f"SsmLambda{ssm_var_counter[0]}"
                                    ssm_var_counter[0] += 1
                                    ssm_replacements[var_name] = param_name
                                    params["LambdaFunctionARN"] = f"${{{var_name}}}"
                                    print(f"[ModulesStack] Converted $.Attributes.{attr_name} -> placeholder: {var_name}")
                                else:
                                    # Try alternative names
                                    alt_names = [
                                        attr_name.lower().replace("-", "").replace("_", ""),
                                        attr_name.lower(),
                                        lambda_base_name.replace("-", ""),
                                        # Try with common variations
                                        f"sd-{lambda_base_name}",
                                        f"ocio-{lambda_base_name}",
                                    ]
                                    for alt in alt_names:
                                        param_name = lambda_arns_by_name.get(alt)
                                        if param_name:
                                            var_name = f"SsmLambda{ssm_var_counter[0]}"
                                            ssm_var_counter[0] += 1
                                            ssm_replacements[var_name] = param_name
                                            params["LambdaFunctionARN"] = f"${{{var_name}}}"
                                            print(f"[ModulesStack] Converted $.Attributes.{attr_name} -> placeholder: {var_name} (via alt: {alt})")
                                            break
                            
                            # Handle ARN pattern (existing logic)
                            m = re.search(r"arn:aws:lambda:[^:]+:\d+:function:([A-Za-z0-9-_]+)", val)
                            if m:
                                raw_name = m.group(1)
                                pe_prefix = f"{project}-{environment_name}-"
                                base = raw_name[len(pe_prefix):] if raw_name.startswith(pe_prefix) else raw_name
                                param_name = lambda_arns_by_name.get(base)
                                if param_name:
                                    var_name = f"SsmLambda{ssm_var_counter[0]}"
                                    ssm_var_counter[0] += 1
                                    ssm_replacements[var_name] = param_name
                                    params["LambdaFunctionARN"] = f"${{{var_name}}}"
                                # Also check ARN mappings
                                elif val in self._arn_ssm_mappings:
                                    ssm_path = self._arn_ssm_mappings[val]
                                    var_name = f"SsmLambda{ssm_var_counter[0]}"
                                    ssm_var_counter[0] += 1
                                    ssm_replacements[var_name] = ssm_path
                                    params["LambdaFunctionARN"] = f"${{{var_name}}}"
                    return {k: _walk(v, ssm_replacements) for k, v in o.items()}
                if isinstance(o, list):
                    return [_walk(v, ssm_replacements) for v in o]
                return o
            return _walk(obj, ssm_replacements)

        # Counter for generating unique SSM placeholder variable names
        ssm_var_counter: List[int] = [0]
        
        def _collect_ssm_replacements(
            obj: Dict[str, Any],
            ssm_replacements: Dict[str, str],
        ) -> Dict[str, Any]:
            """
            Replace ARNs with ${VarN} placeholders and collect SSM mappings.
            
            CloudFormation's {{resolve:ssm:...}} only works at property level,
            NOT inside JSON strings. We use placeholders + Fn.sub() for deploy-time resolution.
            """
            def _walk(o: Any) -> Any:
                if isinstance(o, str):
                    # Check if this is an ARN we have a mapping for
                    if o in self._arn_ssm_mappings:
                        ssm_path = self._arn_ssm_mappings[o]
                        var_name = f"SsmArn{ssm_var_counter[0]}"
                        ssm_var_counter[0] += 1
                        ssm_replacements[var_name] = ssm_path
                        return f"${{{var_name}}}"
                    
                    # Replace renamed intent names to match CDK-deployed Lex bots
                    # QNAIntent was renamed to FAQIntent to avoid conflict with built-in AMAZON.QnAIntent
                    if o == "QNAIntent":
                        return "FAQIntent"
                    
                    return o
                if isinstance(o, dict):
                    return {k: _walk(v) for k, v in o.items()}
                if isinstance(o, list):
                    return [_walk(v) for v in o]
                return o
            return _walk(obj)

        def _render_json_with_placeholders(obj: Dict[str, Any]) -> Tuple[str, Dict[str, str]]:
            """
            Process module JSON template: inject params, sanitize, normalize.
            
            Returns:
                Tuple of (JSON string with ${VarN} placeholders, mapping of VarN -> SSM path)
            """
            data = copy.deepcopy(obj)
            ssm_replacements: Dict[str, str] = {}
            
            # Inject queue params
            def _inject_queue_arns(o: Dict[str, Any]) -> Dict[str, Any]:
                if not queue_arns:
                    return o
                
                # Build lookup from action metadata
                action_queue_display_by_id: Dict[str, str] = {}
                try:
                    md = o.get("Metadata", {})
                    am = md.get("ActionMetadata", {}) if isinstance(md, dict) else {}
                    if isinstance(am, dict):
                        for aid, meta in am.items():
                            if isinstance(meta, dict):
                                params_md = meta.get("parameters")
                                if isinstance(params_md, dict):
                                    qid_md = params_md.get("QueueId")
                                    if isinstance(qid_md, dict):
                                        dn = qid_md.get("displayName")
                                        if isinstance(dn, str) and dn:
                                            action_queue_display_by_id[str(aid)] = dn
                except Exception:
                    pass
                
                if isinstance(o, dict) and isinstance(o.get("Actions"), list):
                    for action in o["Actions"]:
                        if not isinstance(action, dict):
                            continue
                        params = action.get("Parameters")
                        if isinstance(params, dict):
                            qid_val = params.get("QueueId")
                            if isinstance(qid_val, str) and qid_val.startswith("arn:aws:connect:"):
                                ident = action.get("Identifier")
                                qname = action_queue_display_by_id.get(ident) if isinstance(ident, str) else None
                                if qname and qname in queue_arns:
                                    var_name = f"SsmQueue{ssm_var_counter[0]}"
                                    ssm_var_counter[0] += 1
                                    ssm_replacements[var_name] = queue_arns[qname]
                                    params["QueueId"] = f"${{{var_name}}}"
                                elif "BasicQueue" in queue_arns:
                                    var_name = f"SsmQueue{ssm_var_counter[0]}"
                                    ssm_var_counter[0] += 1
                                    ssm_replacements[var_name] = queue_arns["BasicQueue"]
                                    params["QueueId"] = f"${{{var_name}}}"
                            
                            attrs = params.get("Attributes")
                            if isinstance(attrs, dict):
                                for k, v in list(attrs.items()):
                                    if k in (queue_arns or {}) and not (isinstance(v, str) and v.startswith("${")):
                                        var_name = f"SsmQueueAttr{ssm_var_counter[0]}"
                                        ssm_var_counter[0] += 1
                                        ssm_replacements[var_name] = queue_arns[k]
                                        attrs[k] = f"${{{var_name}}}"
                                if lex_attribute_params:
                                    for attr_name, param_name in lex_attribute_params.items():
                                        if attr_name in attrs:
                                            val = attrs[attr_name]
                                            if isinstance(val, str) and val.startswith("arn:aws:lex:") and not val.startswith("${"):
                                                var_name = f"SsmLexAttr{ssm_var_counter[0]}"
                                                ssm_var_counter[0] += 1
                                                ssm_replacements[var_name] = param_name
                                                attrs[attr_name] = f"${{{var_name}}}"
                return o

            def _strip_audio(o: Any) -> Any:
                if isinstance(o, dict):
                    if "audio" in o and isinstance(o["audio"], list):
                        o = {k: v for k, v in o.items() if k != "audio"}
                    return {k: _strip_audio(v) for k, v in o.items()}
                if isinstance(o, list):
                    return [_strip_audio(v) for v in o]
                return o

            def _strip_empty_arrays(o: Any) -> Any:
                """Remove empty arrays from Metadata/ActionMetadata which cause CloudFormation validation errors."""
                if isinstance(o, dict):
                    result = {}
                    for k, v in o.items():
                        # Skip empty arrays (e.g. dynamicParams: [])
                        if isinstance(v, list) and len(v) == 0:
                            continue
                        result[k] = _strip_empty_arrays(v)
                    return result
                if isinstance(o, list):
                    return [_strip_empty_arrays(v) for v in o]
                return o

            def _normalize_actions(o: Any) -> Any:
                if isinstance(o, dict) and "Actions" in o and isinstance(o["Actions"], list):
                    for action in o["Actions"]:
                        if not isinstance(action, dict):
                            continue
                        action_type = action.get("Type")
                        if action_type == "GetParticipantInput":
                            params = action.get("Parameters") or {}
                            store_input_raw = params.get("StoreInput")
                            store_input = False
                            if isinstance(store_input_raw, bool):
                                store_input = store_input_raw
                            elif isinstance(store_input_raw, str):
                                store_input = store_input_raw.strip().lower() in ("true", "1", "yes")

                            transitions = action.setdefault("Transitions", {})
                            errors = transitions.setdefault("Errors", [])
                            
                            fallback_next = None
                            for err in errors:
                                if isinstance(err, dict) and err.get("NextAction"):
                                    if err.get("ErrorType") in ("NoMatchingError", "NoMatchingCondition"):
                                        fallback_next = err["NextAction"]
                                        break
                            if not fallback_next:
                                fallback_next = transitions.get("NextAction") or "EndModule"

                            if not store_input:
                                if not any(isinstance(err, dict) and err.get("ErrorType") == "InputTimeLimitExceeded" for err in errors):
                                    errors.append({"NextAction": fallback_next, "ErrorType": "InputTimeLimitExceeded"})
                            else:
                                transitions["Errors"] = [
                                    err for err in errors 
                                    if not (isinstance(err, dict) and err.get("ErrorType") == "InputTimeLimitExceeded")
                                ]

                            seen_types = set()
                            deduped = []
                            for err in transitions.get("Errors", []):
                                if not isinstance(err, dict):
                                    continue
                                et = err.get("ErrorType")
                                if et in seen_types:
                                    continue
                                seen_types.add(et)
                                deduped.append(err)
                            transitions["Errors"] = deduped
                    return o
                if isinstance(o, dict):
                    return {k: _normalize_actions(v) for k, v in o.items()}
                if isinstance(o, list):
                    return [_normalize_actions(v) for v in o]
                return o

            data = _inject_queue_arns(data)
            data = _collect_ssm_replacements(data, ssm_replacements)
            data = _inject_lambda_params(data, ssm_replacements)
            data = _strip_audio(data)
            data = _normalize_actions(data)
            # Strip empty arrays LAST since _normalize_actions can create new empty arrays
            data = _strip_empty_arrays(data)
            return json.dumps(data), ssm_replacements

        def _create_module(
            *,
            logical_id: str,
            name: str,
            description: str,
            template: Dict[str, Any],
        ) -> tuple[connect.CfnContactFlowModule, List[str]]:
            """
            Create a Contact Flow Module using standard CfnContactFlowModule.
            
            Strips unsupported actions (InvokeLambdaFunction, UpdateContactAttributes,
            ConnectParticipantWithLexBot) from the module content before deployment.
            
            Returns:
                - The created CfnContactFlowModule
                - List of action types that were stripped
            """
            # Strip unsupported actions first
            cleaned_template, stripped_actions = _strip_unsupported_module_actions(template)
            
            if stripped_actions:
                action_counts = {}
                for a in stripped_actions:
                    action_counts[a] = action_counts.get(a, 0) + 1
                summary = ", ".join(f"{k}({v})" for k, v in action_counts.items())
                print(f"[ModulesStack] WARNING: Stripped unsupported actions from {name}: {summary}")
                print(f"[ModulesStack]    -> Module will deploy but these actions need manual re-addition via Console")
            
            # Get content from template - it might be nested under "content"
            if "content" in cleaned_template and isinstance(cleaned_template["content"], dict):
                content_obj = cleaned_template["content"]
            else:
                content_obj = cleaned_template
            
            # Process content - apply cleanup transformations, collect SSM replacements
            content_json, ssm_replacements = _render_json_with_placeholders(content_obj)
            
            # If we have SSM replacements, use Fn.sub() for deploy-time resolution
            if ssm_replacements:
                # Build substitution map: VarN -> SSM dynamic reference
                sub_map: Dict[str, str] = {}
                for var_name, ssm_path in ssm_replacements.items():
                    sub_map[var_name] = f"{{{{resolve:ssm:{ssm_path}}}}}"
                final_content = Fn.sub(content_json, sub_map)
                print(f"[ModulesStack] {name}: Using Fn.sub with {len(ssm_replacements)} SSM replacements for deploy-time resolution")
            else:
                final_content = content_json
            
            module = connect.CfnContactFlowModule(
                self,
                logical_id,
                instance_arn=instance_arn,
                name=name,
                description=description or f"Module: {name}",
                content=final_content,
            )
            return module, stripped_actions

        # Track modules with stripped actions for info message
        modules_with_stripped_actions: List[str] = []

        # Create broadcast module
        # Use original name without project prefix - flows reference modules by their original names
        broadcast_name = "BroadcastModule"
        broadcast_module, stripped = _create_module(
            logical_id="BroadcastModule",
            name=broadcast_name,
            description="Broadcast announcements module",
            template=broadcast_module_template,
        )
        if stripped:
            modules_with_stripped_actions.append(f"{broadcast_name} ({', '.join(set(stripped))})")
        
        broadcast_arn = broadcast_module.attr_contact_flow_module_arn
        broadcast_id = cdk.Fn.select(3, cdk.Fn.split("/", broadcast_module.attr_contact_flow_module_arn))
        _register_module("BroadcastModule", broadcast_arn, broadcast_id)
        self.broadcast_module_arn = broadcast_arn

        # Create emergency module
        # Use original name without project prefix - flows reference modules by their original names
        emergency_name = "Emergency-Weather-Module"
        emergency_module, stripped = _create_module(
            logical_id="EmergencyModule",
            name=emergency_name,
            description="Emergency / Weather module",
            template=emergency_module_template,
        )
        if stripped:
            modules_with_stripped_actions.append(f"{emergency_name} ({', '.join(set(stripped))})")
        
        emergency_arn = emergency_module.attr_contact_flow_module_arn
        emergency_id = cdk.Fn.select(3, cdk.Fn.split("/", emergency_module.attr_contact_flow_module_arn))
        _register_module("Emergency-Weather Module", emergency_arn, emergency_id)
        self.emergency_module_arn = emergency_arn

        # Create extra modules
        if extra_modules:
            for logical_name, template_obj in extra_modules.items():
                safe_name = "".join([c for c in logical_name if c.isalnum() or c in ("-", "_")]).strip()
                if not safe_name:
                    continue
                
                # Use original name without project prefix - flows reference modules by their original names
                module_display_name = safe_name
                extra_module, stripped = _create_module(
                    logical_id=f"{safe_name.replace('-', '').replace('_', '')}Module",
                    name=module_display_name,
                    description=f"Module: {logical_name}",
                    template=template_obj,
                )
                if stripped:
                    modules_with_stripped_actions.append(f"{module_display_name} ({', '.join(set(stripped))})")
                
                module_arn = extra_module.attr_contact_flow_module_arn
                module_id = cdk.Fn.select(3, cdk.Fn.split("/", extra_module.attr_contact_flow_module_arn))
                _register_module(logical_name, module_arn, module_id)
                
                # Create alias for common module types
                lowered = safe_name.lower()
                if lowered in ("sms", "sms-module"):
                    self.module_arns["sms-module"] = module_arn

        # Create modules from discovered resources
        for module_name, module_data in discovered_modules.items():
            # Skip if we already created this module
            safe_name = "".join([c for c in module_name if c.isalnum() or c in ("-", "_")]).strip()
            if module_name in self.module_arns or safe_name in self.module_arns:
                continue
            if module_name in ("BroadcastModule", "Emergency-Weather Module"):
                continue
            
            if not safe_name:
                continue
            
            # Use original name without project prefix - flows reference modules by their original names
            original_name = module_data.get("name", safe_name)
            module_display_name = original_name
            # Ensure description is not empty
            module_description = module_data.get("description") or f"Discovered module: {module_name}"
            
            discovered_module, stripped = _create_module(
                logical_id=f"Discovered{safe_name.replace('-', '').replace('_', '')}Module",
                name=module_display_name,
                description=module_description,
                template=module_data,
            )
            if stripped:
                modules_with_stripped_actions.append(f"{module_display_name} ({', '.join(set(stripped))})")
            
            discovered_arn = discovered_module.attr_contact_flow_module_arn
            discovered_id = cdk.Fn.select(3, cdk.Fn.split("/", discovered_module.attr_contact_flow_module_arn))
            _register_module(module_name, discovered_arn, discovered_id)
        
        # Print summary of modules with stripped actions
        if modules_with_stripped_actions:
            print(f"\n[ModulesStack] ⚠️  {len(modules_with_stripped_actions)} modules had unsupported actions stripped:")
            for name in modules_with_stripped_actions:
                print(f"[ModulesStack]    - {name}")
            print(f"[ModulesStack] These modules deploy successfully but require manual action re-addition via Console.\n")

    def _load_discovered_modules(self, instance_folder: str) -> Dict[str, Dict[str, Any]]:
        """Load module definitions from resources/connect/instances/{instance}/modules/."""
        modules_path = os.path.join(RESOURCES_DIR, "connect", "instances", instance_folder, "modules")
        if not os.path.isdir(modules_path):
            return {}
        
        result = {}
        for fname in os.listdir(modules_path):
            if not fname.lower().endswith(".json"):
                continue
            file_path = os.path.join(modules_path, fname)
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                module_name = data.get("name", os.path.splitext(fname)[0])
                result[module_name] = data
            except Exception:
                continue
        
        return result
