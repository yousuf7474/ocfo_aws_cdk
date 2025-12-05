import copy
import json
import re
from typing import Any, Dict

import aws_cdk as cdk
from aws_cdk import Stack, aws_connect as connect, aws_ssm as ssm


class ModulesStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn_ssm_param: str,
        broadcast_module_template: Dict[str, Any],
        emergency_module_template: Dict[str, Any],
        lambda_params_by_name: Dict[str, str] | None = None,
        queue_params: Dict[str, str] | None = None,
        extra_modules: Dict[str, Dict[str, Any]] | None = None,
        lex_attribute_params: Dict[str, str] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        instance_arn = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "InstanceIdParam",
            parameter_name=connect_instance_arn_ssm_param,
            simple_name=False,
        ).string_value

        # Track the SSM parameter name for every module we publish so other stacks
        # (e.g., ContactFlows) can remap legacy ARNs to dynamic references.
        self.module_param_paths: Dict[str, str] = {}

        def _register_module_param(module_name: str, param: ssm.StringParameter) -> None:
            """Expose each module's SSM parameter path using its template name."""
            self.module_param_paths[module_name] = param.parameter_name

        def _inject_lambda_params(obj: Dict[str, Any]) -> Dict[str, Any]:
            if not lambda_params_by_name:
                return obj
            def _walk(o: Any) -> Any:
                if isinstance(o, dict):
                    if "Parameters" in o and isinstance(o["Parameters"], dict):
                        params = o["Parameters"]
                        if "LambdaFunctionARN" in params and isinstance(params["LambdaFunctionARN"], str):
                            val = params["LambdaFunctionARN"]
                            m = re.search(r"arn:aws:lambda:[^:]+:\d+:function:([A-Za-z0-9-_]+)", val)
                            if m:
                                raw_name = m.group(1)
                                pe_prefix = f"{project}-{environment_name}-"
                                base = raw_name[len(pe_prefix):] if raw_name.startswith(pe_prefix) else raw_name
                                target = lambda_params_by_name.get(base)
                                if target:
                                    params["LambdaFunctionARN"] = f"{{{{resolve:ssm:{target}}}}}"
                    return {k: _walk(v) for k, v in o.items()}
                if isinstance(o, list):
                    return [_walk(v) for v in o]
                return o
            return _walk(obj)

        # Create flow modules from provided JSON templates
        def _render_json(obj: Dict[str, Any]) -> str:
            """Process module JSON template: inject lambda params, sanitize, and normalize."""
            # Deep copy to avoid mutating original
            data = copy.deepcopy(obj)
            # Inject queue/module parameters (QueueId, Attributes) using SSM dynamic references
            def _inject_queue_params(o: Dict[str, Any]) -> Dict[str, Any]:
                """
                Replace hardcoded Connect Queue ARNs with SSM dynamic references based on queue_params.
                Also updates any Attributes map entries to use SSM params.
                """
                if not queue_params:
                    return o
                # Build a lookup of action identifier -> queue display name from editor metadata, when present
                action_queue_display_by_id: Dict[str, str] = {}
                try:
                    md = o.get("Metadata", {})
                    am = md.get("ActionMetadata", {}) if isinstance(md, dict) else {}
                    if isinstance(am, dict):
                        for aid, meta in am.items():
                            if not isinstance(meta, dict):
                                continue
                            params_md = meta.get("parameters")
                            if isinstance(params_md, dict):
                                qid_md = params_md.get("QueueId")
                                if isinstance(qid_md, dict):
                                    dn = qid_md.get("displayName")
                                    if isinstance(dn, str) and dn:
                                        action_queue_display_by_id[str(aid)] = dn
                except Exception:
                    action_queue_display_by_id = {}
                # Walk actions to adjust QueueId and Attributes
                if isinstance(o, dict) and isinstance(o.get("Actions"), list):
                    for action in o["Actions"]:
                        if not isinstance(action, dict):
                            continue
                        params = action.get("Parameters")
                        if isinstance(params, dict):
                            # Replace QueueId ARNs with SSM dynamic references when we can resolve the queue name
                            qid_val = params.get("QueueId")
                            if isinstance(qid_val, str) and qid_val.startswith("arn:aws:connect:"):
                                ident = action.get("Identifier")
                                qname = action_queue_display_by_id.get(ident) if isinstance(ident, str) else None
                                if qname and qname in queue_params:
                                    params["QueueId"] = f"{{{{resolve:ssm:{queue_params[qname]}}}}}"
                                elif "BasicQueue" in queue_params and (qname is None or qname == "BasicQueue"):
                                    # Fallback for simple modules that target a single BasicQueue
                                    params["QueueId"] = f"{{{{resolve:ssm:{queue_params['BasicQueue']}}}}}"
                            # Replace any Attributes map values that correspond to known queues
                            attrs = params.get("Attributes")
                            if isinstance(attrs, dict):
                                for k, v in list(attrs.items()):
                                    if k in (queue_params or {}) and not (isinstance(v, str) and v.startswith("{{resolve:ssm:")):
                                        attrs[k] = f"{{{{resolve:ssm:{queue_params[k]}}}}}"
                                if lex_attribute_params:
                                    for attr_name, param_name in lex_attribute_params.items():
                                        if attr_name in attrs:
                                            val = attrs[attr_name]
                                            if isinstance(val, str) and val.startswith("arn:aws:lex:") and not val.startswith("{{resolve:ssm:"):
                                                attrs[attr_name] = f"{{{{resolve:ssm:{param_name}}}}}"
                return o

            # Sanitize editor metadata not accepted by API
            def _strip_audio(o: Any) -> Any:
                if isinstance(o, dict):
                    if "audio" in o and isinstance(o["audio"], list):
                        o = {k: v for k, v in o.items() if k != "audio"}
                    return {k: _strip_audio(v) for k, v in o.items()}
                if isinstance(o, list):
                    return [_strip_audio(v) for v in o]
                return o

            # Normalize module actions for API acceptance
            def _normalize_actions(o: Any) -> Any:
                if isinstance(o, dict) and "Actions" in o and isinstance(o["Actions"], list):
                    for action in o["Actions"]:
                        if not isinstance(action, dict):
                            continue
                        # Ensure timeout error branch exists for input actions (only when StoreInput == False)
                        action_type = action.get("Type")
                        if action_type == "GetParticipantInput":
                            params = action.get("Parameters") or {}
                            # Parameters may come as strings "True"/"False"; normalize to bool
                            store_input_raw = params.get("StoreInput")
                            store_input = False
                            if isinstance(store_input_raw, bool):
                                store_input = store_input_raw
                            elif isinstance(store_input_raw, str):
                                store_input = store_input_raw.strip().lower() in ("true", "1", "yes", "y", "on")

                            transitions = action.setdefault("Transitions", {})
                            errors = transitions.setdefault("Errors", [])
                            # Determine a reasonable fallback next action
                            fallback_next = None
                            for err in errors:
                                if isinstance(err, dict) and err.get("NextAction"):
                                    # Prefer an existing generic fallback
                                    if err.get("ErrorType") in ("NoMatchingError", "NoMatchingCondition", "InvalidPhoneNumber"):
                                        fallback_next = err["NextAction"]
                                        break
                            if not fallback_next:
                                fallback_next = transitions.get("NextAction") or "EndModule"

                            # For StoreInput == False: require the timeout error
                            if not store_input:
                                if not any(isinstance(err, dict) and err.get("ErrorType") == "InputTimeLimitExceeded" for err in errors):
                                    errors.append({"NextAction": fallback_next, "ErrorType": "InputTimeLimitExceeded"})
                            else:
                                # For StoreInput == True: remove timeout if present (not valid in some variants)
                                pruned = []
                                for err in errors:
                                    if isinstance(err, dict) and err.get("ErrorType") == "InputTimeLimitExceeded":
                                        continue
                                    pruned.append(err)
                                transitions["Errors"] = pruned

                            # Always dedupe by ErrorType while preserving first occurrence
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

            data = _inject_queue_params(data)
            data = _strip_audio(data)
            data = _normalize_actions(data)
            return json.dumps(data)

        self.broadcast_module = connect.CfnContactFlowModule(
            self, "BroadcastModule",
            instance_arn=instance_arn,
            name="BroadcastModule",
            description="Broadcast announcements module",
            state="ACTIVE",
            content=_render_json(_inject_lambda_params(broadcast_module_template)),
        )

        self.emergency_module = connect.CfnContactFlowModule(
            self, "EmergencyModule",
            instance_arn=instance_arn,
            name="Emergency-Weather Module",
            description="Emergency / Weather module",
            state="ACTIVE",
            content=_render_json(_inject_lambda_params(emergency_module_template)),
        )

        self.broadcast_module_param = ssm.StringParameter(
            self,
            "BroadcastModuleParam",
            parameter_name=f"/connect/{project}/{environment_name}/module/broadcast",
            string_value=self.broadcast_module.attr_contact_flow_module_arn,
        )
        _register_module_param("BroadcastModule", self.broadcast_module_param)
        self.broadcast_module_id_param = ssm.StringParameter(
            self,
            "BroadcastModuleIdParam",
            parameter_name=f"/connect/{project}/{environment_name}/module/broadcast/id",
            string_value=cdk.Fn.select(3, cdk.Fn.split("/", self.broadcast_module.attr_contact_flow_module_arn)),
        )
        self.emergency_module_param = ssm.StringParameter(
            self,
            "EmergencyModuleParam",
            parameter_name=f"/connect/{project}/{environment_name}/module/emergency",
            string_value=self.emergency_module.attr_contact_flow_module_arn,
        )
        _register_module_param("Emergency-Weather Module", self.emergency_module_param)
        self.emergency_module_id_param = ssm.StringParameter(
            self,
            "EmergencyModuleIdParam",
            parameter_name=f"/connect/{project}/{environment_name}/module/emergency/id",
            string_value=cdk.Fn.select(3, cdk.Fn.split("/", self.emergency_module.attr_contact_flow_module_arn)),
        )

        # Any extra modules provided: deploy and publish SSM
        if extra_modules:
            for logical_name, template_obj in extra_modules.items():
                safe_name = "".join([c for c in logical_name if c.isalnum() or c in ("-", "_")]).strip()
                if not safe_name:
                    continue
                module = connect.CfnContactFlowModule(
                    self,
                    f"{safe_name}Module",
                    instance_arn=instance_arn,
                    name=safe_name,
                    description=f"Module: {logical_name}",
                    state="ACTIVE",
                    content=_render_json(_inject_lambda_params(template_obj)),
                )
                module_arn_param = ssm.StringParameter(
                    self,
                    f"{safe_name}ModuleArnParam",
                    parameter_name=f"/connect/{project}/{environment_name}/module/{safe_name}",
                    string_value=module.attr_contact_flow_module_arn,
                )
                _register_module_param(logical_name, module_arn_param)
                ssm.StringParameter(
                    self,
                    f"{safe_name}ModuleIdParam",
                    parameter_name=f"/connect/{project}/{environment_name}/module/{safe_name}/id",
                    string_value=cdk.Fn.select(3, cdk.Fn.split("/", module.attr_contact_flow_module_arn)),
                )
                # Provide stable alias paths expected by contact flows (e.g., /module/sms)
                lowered = safe_name.lower()
                if lowered in ("sms", "sms-module"):
                    ssm.StringParameter(
                        self,
                        "SmsModuleArnAliasParam",
                        parameter_name=f"/connect/{project}/{environment_name}/module/sms",
                        string_value=module.attr_contact_flow_module_arn,
                    )
                    ssm.StringParameter(
                        self,
                        "SmsModuleIdAliasParam",
                        parameter_name=f"/connect/{project}/{environment_name}/module/sms/id",
                        string_value=cdk.Fn.select(3, cdk.Fn.split("/", module.attr_contact_flow_module_arn)),
                    )


