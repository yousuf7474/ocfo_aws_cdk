import copy
import json
from typing import Any, Dict

import aws_cdk as cdk
from aws_cdk import Stack, aws_connect as connect, aws_ssm as ssm


def replace_values(obj: Any, mapping: Dict[str, str]) -> Any:
    if isinstance(obj, dict):
        return {k: replace_values(v, mapping) for k, v in obj.items()}
    if isinstance(obj, list):
        return [replace_values(v, mapping) for v in obj]
    if isinstance(obj, str):
        for key, param_name in mapping.items():
            # Replace literal ARN occurrences with SSM dynamic token
            if key in obj:
                obj = obj.replace(key, f"{{{{resolve:ssm:{param_name}}}}}")
        return obj
    return obj


class ContactFlowsStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn_ssm_param: str,
        ccu_flow_template: Dict[str, Any],
        oft_flow_template: Dict[str, Any],
        ccu_customer_queue_flow_template: Dict[str, Any] | None = None,
        oft_customer_queue_flow_template: Dict[str, Any] | None = None,
        hours_params: Dict[str, str],
        queue_params: Dict[str, str],
        module_params: Dict[str, str],
        inqueue_param: str,
        lambda_arn_param: str | None = None,
        lex_params: Dict[str, str] | None = None,
        wisdom_assistant_param: str | None = None,
        survey_flow_param: str | None = None,
        # Optional Service Desk (OCIO) flows and params
        sd_main_flow_template: Dict[str, Any] | None = None,
        sd_status_check_flow_template: Dict[str, Any] | None = None,
        sd_customer_queue_flow_template: Dict[str, Any] | None = None,
        ocio_hours_id_param: str | None = None,
        vip_lambda_param: str | None = None,
        zendesk_lambda_param: str | None = None,
        lex_sd_main_menu_param: str | None = None,
        prompt_shortmusic_param: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        instance_arn = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "InstanceIdParam",
            parameter_name=connect_instance_arn_ssm_param,
            simple_name=False,
        ).string_value

        # Build mapping from hard-coded ARNs in JSON to SSM dynamic refs
        arn_mapping: Dict[str, str] = {}

        # Hours
        arn_mapping["OFT-Unclaimed Property"] = hours_params["oft"]
        arn_mapping["CCU-Central Collection Unit"] = hours_params["ccu"]

        # Known queue ARNs will be replaced via parameter names by their keys in attributes
        # Also map explicit ARNs that might appear in templates to params
        arn_mapping.update({
            # Placeholders: keys here are not matched by name, but strings containing these cues will get replaced
            # We will also replace in Attributes like $.Attributes.SearchQueue etc. by leaving them as-is
        })

        # In-queue flow ARN mapping for OCFOCustomerQueue (legacy placeholders)
        # OFT legacy OCFOCustomerQueue flow id
        arn_mapping["a544fe98-c7a5-4db1-b8bb-7917f9ee50b1"] = inqueue_param
        # CCU legacy OCFOCustomerQueue flow id
        arn_mapping["90e43bb1-6616-4230-ab74-9215e4fe8011"] = inqueue_param

        # Flow modules (emergency/broadcast) mapping by name cues
        arn_mapping["BroadcastModule"] = module_params["broadcast"]
        arn_mapping["Emergency-Weather Module"] = module_params["emergency"]
        arn_mapping["EmergencyWeatherModule"] = module_params["emergency"]

        # Lex aliases/bots (OFT menus, CCU FAQ, CCU Main Menu)
        # We will also override attributes explicitly below; this mapping is a fallback for literal occurrences
        if lex_params:
            for k, v in lex_params.items():
                arn_mapping[k] = v

        # Wisdom Assistant ARN mapping
        if wisdom_assistant_param:
            # Replace hardcoded Wisdom Assistant ARNs from us-west-2 with SSM parameter reference
            arn_mapping["arn:aws:wisdom:us-west-2:648867426675:assistant/cbff5dd7-cdbe-4dbd-809c-51c71dc1599d"] = wisdom_assistant_param

        # Optionally create CCU Customer Queue flow from template and publish its ARN to SSM
        ccu_customer_queue_param = None
        if ccu_customer_queue_flow_template is not None and prompt_shortmusic_param is not None:
            def _override_prompt_arn_ccu(data: Dict[str, Any]) -> Dict[str, Any]:
                def _walk(o: Any) -> Any:
                    if isinstance(o, dict):
                        if "PromptId" in o and isinstance(o["PromptId"], str) and "/prompt/" in o["PromptId"]:
                            o["PromptId"] = f"{{{{resolve:ssm:{prompt_shortmusic_param}}}}}"
                        return {k: _walk(v) for k, v in o.items()}
                    if isinstance(o, list):
                        return [_walk(v) for v in o]
                    if isinstance(o, str) and o.startswith("arn:aws:connect:") and "/prompt/" in o:
                        return f"{{{{resolve:ssm:{prompt_shortmusic_param}}}}}"
                    return o
                return _walk(data)

            ccu_cq_content = json.dumps(_override_prompt_arn_ccu(copy.deepcopy(ccu_customer_queue_flow_template)))

            ccu_cq_flow = connect.CfnContactFlow(
                self,
                "CcuCustomerQueueFlow",
                instance_arn=instance_arn,
                name=f"{project}-{environment_name}-OCFO-CCU-Customer-Queue",
                description="CCU customer queue flow",
                state="ACTIVE",
                type="CUSTOMER_QUEUE",
                content=ccu_cq_content,
            )

            ccu_customer_queue_param = ssm.StringParameter(
                self,
                "CcuCustomerQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/flow/ccu/customer-queue",
                string_value=ccu_cq_flow.attr_contact_flow_arn,
            )

        # Optionally create OFT Customer Queue flow from template and publish its ARN to SSM
        oft_customer_queue_param = None
        if oft_customer_queue_flow_template is not None and prompt_shortmusic_param is not None and lex_params is not None:
            def _override_prompt_and_lex_oft(data: Dict[str, Any]) -> Dict[str, Any]:
                def _walk(o: Any) -> Any:
                    if isinstance(o, dict):
                        # Replace prompt ARNs
                        if "PromptId" in o and isinstance(o["PromptId"], str) and "/prompt/" in o["PromptId"]:
                            o["PromptId"] = f"{{{{resolve:ssm:{prompt_shortmusic_param}}}}}"
                        # Replace Lex bot ARNs in LexV2Bot.AliasArn
                        if "LexV2Bot" in o and isinstance(o["LexV2Bot"], dict):
                            alias_arn = o["LexV2Bot"].get("AliasArn")
                            if isinstance(alias_arn, str) and "GMDZOTMTJI" in alias_arn and "lex_oft_menu_alias" in lex_params:
                                o["LexV2Bot"]["AliasArn"] = f"{{{{resolve:ssm:{lex_params['lex_oft_menu_alias']}}}}}"
                        # Replace MenuSelectionLexBot in Attributes
                        if "Attributes" in o and isinstance(o["Attributes"], dict):
                            if "MenuSelectionLexBot" in o["Attributes"] and "lex_oft_menu_alias" in lex_params:
                                o["Attributes"]["MenuSelectionLexBot"] = f"{{{{resolve:ssm:{lex_params['lex_oft_menu_alias']}}}}}"
                        return {k: _walk(v) for k, v in o.items()}
                    if isinstance(o, list):
                        return [_walk(v) for v in o]
                    if isinstance(o, str):
                        # Replace prompt ARNs in strings
                        if o.startswith("arn:aws:connect:") and "/prompt/" in o:
                            return f"{{{{resolve:ssm:{prompt_shortmusic_param}}}}}"
                    return o
                return _walk(data)

            oft_cq_content = json.dumps(_override_prompt_and_lex_oft(copy.deepcopy(oft_customer_queue_flow_template)))

            oft_cq_flow = connect.CfnContactFlow(
                self,
                "OftCustomerQueueFlow",
                instance_arn=instance_arn,
                name=f"{project}-{environment_name}-OCFO-OFT-Unclaimed-Property-Customer-Queue",
                description="OFT Unclaimed Property customer queue flow",
                state="ACTIVE",
                type="CUSTOMER_QUEUE",
                content=oft_cq_content,
            )

            oft_customer_queue_param = ssm.StringParameter(
                self,
                "OftCustomerQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/flow/oft/customer-queue",
                string_value=oft_cq_flow.attr_contact_flow_arn,
            )

        def _override_hours_ids(obj: Any, hours_key: str) -> Any:
            if isinstance(obj, dict):
                # If a Parameters block contains HoursOfOperationId, force it to SSM-resolved ID
                if "Parameters" in obj and isinstance(obj["Parameters"], dict) and "HoursOfOperationId" in obj["Parameters"]:
                    obj["Parameters"]["HoursOfOperationId"] = f"{{{{resolve:ssm:{hours_params[hours_key]}}}}}"
                return {k: _override_hours_ids(v, hours_key) for k, v in obj.items()}
            if isinstance(obj, list):
                return [_override_hours_ids(v, hours_key) for v in obj]
            return obj

        def _override_attribute_arns(obj: Any) -> Any:
            if isinstance(obj, dict):
                if "Parameters" in obj and isinstance(obj["Parameters"], dict):
                    attrs = obj["Parameters"].get("Attributes")
                    if isinstance(attrs, dict):
                        # Replace queue attributes
                        for key, param_name in queue_params.items():
                            if key in attrs:
                                attrs[key] = f"{{{{resolve:ssm:{param_name}}}}}"
                        # Replace modules
                        if "EmergencyWeatherModule" in attrs:
                            attrs["EmergencyWeatherModule"] = f"{{{{resolve:ssm:{module_params['emergency']}}}}}"
                        if "BroadcastModule" in attrs:
                            attrs["BroadcastModule"] = f"{{{{resolve:ssm:{module_params['broadcast']}}}}}"
                        # Replace in-queue flow
                        # OFT flows should use OFT customer queue flow if available, otherwise fall back to generic inqueue
                        if "OCFOCustomerQueue" in attrs:
                            # Determine which customer queue flow to use based on context
                            # For OFT flows, prefer OFT customer queue; for CCU flows, prefer CCU customer queue
                            target_param_name = inqueue_param
                            if oft_customer_queue_param is not None:
                                # If this is an OFT flow (check by looking for OFT-specific attributes)
                                if "MenuSelectionLexBot" in attrs or "SearchQueue" in attrs:
                                    target_param_name = oft_customer_queue_param.parameter_name
                            elif ccu_customer_queue_param is not None:
                                # For CCU flows, use CCU customer queue
                                target_param_name = ccu_customer_queue_param.parameter_name
                            attrs["OCFOCustomerQueue"] = f"{{{{resolve:ssm:{target_param_name}}}}}"
                        # Replace Lex Bot/Alias attributes
                        if lex_params:
                            if "MainMenuBotEnglish" in attrs and "lex_ccu_main_menu" in lex_params:
                                attrs["MainMenuBotEnglish"] = f"{{{{resolve:ssm:{lex_params['lex_ccu_main_menu']}}}}}"
                            if "MainMenuBotSpanish" in attrs and "lex_ccu_main_menu_es" in lex_params:
                                attrs["MainMenuBotSpanish"] = f"{{{{resolve:ssm:{lex_params['lex_ccu_main_menu_es']}}}}}"
                            if "MenuSelectionLexBot" in attrs and "lex_oft_menu_alias" in lex_params:
                                attrs["MenuSelectionLexBot"] = f"{{{{resolve:ssm:{lex_params['lex_oft_menu_alias']}}}}}"
                return {k: _override_attribute_arns(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [_override_attribute_arns(v) for v in obj]
            return obj

        def _normalize_actions(data: Dict[str, Any]) -> Dict[str, Any]:
            import re
            actions = data.get("Actions")
            if not isinstance(actions, list):
                return data

            # First pass: sanitize identifiers and build mapping
            id_map: Dict[str, str] = {}
            for idx, action in enumerate(actions):
                if not isinstance(action, dict):
                    continue
                raw_id = action.get("Identifier")
                if not isinstance(raw_id, str):
                    sanitized = f"Action{idx}"
                else:
                    # Valid identifiers: letters, numbers, dash, underscore
                    if re.match(r"^[A-Za-z0-9_-]+$", raw_id):
                        sanitized = raw_id
                    else:
                        sanitized = f"Action{idx}"
                id_map[str(raw_id)] = sanitized
                action["Identifier"] = sanitized

            # Second pass: normalize parameters and fix transitions using id_map
            for idx, action in enumerate(actions):
                if not isinstance(action, dict):
                    continue
                params = action.get("Parameters")
                if isinstance(params, dict):
                    # Replace any literal QueueId ARN with dynamic attribute reference
                    qid = params.get("QueueId")
                    if isinstance(qid, str) and qid.startswith("arn:aws:connect:"):
                        params["QueueId"] = "$.Attributes.SearchQueue"

                    # Replace FlowModuleId with SSM ID parameters
                    fmid = params.get("FlowModuleId")
                    if isinstance(fmid, str):
                        identifier = action.get("Identifier", "")
                        if "BroadcastModule" in identifier:
                            params["FlowModuleId"] = f"{{{{resolve:ssm:{module_params['broadcast']}/id}}}}"
                        else:
                            params["FlowModuleId"] = f"{{{{resolve:ssm:{module_params['emergency']}/id}}}}"

                    # Replace LambdaFunctionARN with SSM param if provided
                    if lambda_arn_param and "LambdaFunctionARN" in params:
                        params["LambdaFunctionARN"] = f"{{{{resolve:ssm:{lambda_arn_param}}}}}"

                    # Event hooks mapping: preserve other hooks and replace only keys present
                    ev = params.get("EventHooks")
                    if isinstance(ev, dict):
                        # CustomerQueue → in-queue flow param (only if present)
                        if "CustomerQueue" in ev:
                            target_param_name = (
                                ccu_customer_queue_param.parameter_name if ccu_customer_queue_param is not None else inqueue_param
                            )
                            ev["CustomerQueue"] = f"{{{{resolve:ssm:{target_param_name}}}}}"
                        # Preserve and parametrize survey hook if present (only if present)
                        if survey_flow_param and "CustomerRemaining" in ev:
                            ev["CustomerRemaining"] = f"{{{{resolve:ssm:{survey_flow_param}}}}}"
                        # Remove any unsupported keys (if any)
                        for k in list(ev.keys()):
                            if k not in ("CustomerQueue", "CustomerRemaining"):
                                del ev[k]

                    # Wisdom Assistant override
                    # Check if WisdomAssistantArn exists and contains hardcoded ARN from wrong region/account
                    wisdom_arn = params.get("WisdomAssistantArn")
                    if isinstance(wisdom_arn, str):
                        # Check if it's the hardcoded ARN from us-west-2 that needs to be replaced
                        if "arn:aws:wisdom:us-west-2:648867426675:assistant/cbff5dd7-cdbe-4dbd-809c-51c71dc1599d" in wisdom_arn:
                            if wisdom_assistant_param:
                                # Replace with SSM parameter reference
                                params["WisdomAssistantArn"] = f"{{{{resolve:ssm:{wisdom_assistant_param}}}}}"
                            else:
                                # No Wisdom configured: convert action to a simple message so the flow remains valid
                                action["Type"] = "MessageParticipant"
                                action["Parameters"] = {"Text": "Knowledge assistant is not configured in this environment."}
                        elif wisdom_assistant_param and not wisdom_arn.startswith("{{resolve:ssm:"):
                            # If it's not already an SSM reference and we have a param, replace it
                            params["WisdomAssistantArn"] = f"{{{{resolve:ssm:{wisdom_assistant_param}}}}}"
                        elif not wisdom_assistant_param:
                            # If no Wisdom available, convert to a harmless message action
                            action["Type"] = "MessageParticipant"
                            action["Parameters"] = {"Text": "Knowledge assistant is not configured in this environment."}

                    # Lex alias override inside LexV2Bot
                    lex_cfg = params.get("LexV2Bot")
                    if isinstance(lex_cfg, dict):
                        alias_arn = lex_cfg.get("AliasArn")
                        if isinstance(alias_arn, str):
                            # Detect which alias and replace with SSM
                            if "GMDZOTMTJI" in alias_arn and lex_params and "lex_oft_menu_alias" in lex_params:
                                lex_cfg["AliasArn"] = f"{{{{resolve:ssm:{lex_params['lex_oft_menu_alias']}}}}}"
                            if "47RGPFICWG" in alias_arn and lex_params:
                                # Prefer friendly key; fall back to legacy full-ARN key for backwards compatibility
                                if "lex_ccu_faq_alias" in lex_params:
                                    lex_cfg["AliasArn"] = f"{{{{resolve:ssm:{lex_params['lex_ccu_faq_alias']}}}}}"
                                elif "arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/QJ3ZE2YYKV" in lex_params:
                                    lex_cfg["AliasArn"] = f"{{{{resolve:ssm:{lex_params['arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/QJ3ZE2YYKV']}}}}}"

                # Fix transitions to point to sanitized identifiers
                trans = action.get("Transitions")
                if isinstance(trans, dict):
                    next_act = trans.get("NextAction")
                    if isinstance(next_act, str) and next_act in id_map:
                        trans["NextAction"] = id_map[next_act]
                    # Conditions
                    conds = trans.get("Conditions")
                    if isinstance(conds, list):
                        for cond in conds:
                            if isinstance(cond, dict):
                                na = cond.get("NextAction")
                                if isinstance(na, str) and na in id_map:
                                    cond["NextAction"] = id_map[na]
                    # Errors
                    errs = trans.get("Errors")
                    if isinstance(errs, list):
                        for err in errs:
                            if isinstance(err, dict):
                                ena = err.get("NextAction")
                                if isinstance(ena, str) and ena in id_map:
                                    err["NextAction"] = id_map[ena]
            return data

        def inject_params(template: Dict[str, Any], hours_key: str) -> str:
            # Deep copy to avoid mutating inputs
            data = copy.deepcopy(template)
            # Replace obvious literal ARNs/names with SSM dynamic refs
            data = replace_values(data, arn_mapping)
            # Force HoursOfOperationId to be an ID (not ARN) via SSM resolution
            data = _override_hours_ids(data, hours_key)
            # Force Attributes values (queues/modules/flow) to resolve from SSM
            data = _override_attribute_arns(data)
            # Normalize remaining action parameters (QueueId, FlowModuleId, EventHooks)
            data = _normalize_actions(data)
            # Ensure instance-specific fields resolved at deploy
            return json.dumps(data)

        # Create flows
        connect.CfnContactFlow(
            self,
            "CcuMainFlow",
            instance_arn=instance_arn,
            name=f"{project}-{environment_name}-OCFO-CCU-MainFlow",
            description="OCFO CCU Main Flow",
            state="ACTIVE",
            type="CONTACT_FLOW",
            content=inject_params(ccu_flow_template, "ccu"),
        )

        connect.CfnContactFlow(
            self,
            "OftMainFlow",
            instance_arn=instance_arn,
            name=f"{project}-{environment_name}-OCFO-OFT-Unclaimed-Property-Flow",
            description="OCFO OFT Unclaimed Property Flow",
            state="ACTIVE",
            type="CONTACT_FLOW",
            content=inject_params(oft_flow_template, "oft"),
        )

        # ---------------- Optional: Service Desk (OCIO) flows ----------------
        if sd_main_flow_template and sd_status_check_flow_template and sd_customer_queue_flow_template and ocio_hours_id_param and lex_sd_main_menu_param and prompt_shortmusic_param and vip_lambda_param and zendesk_lambda_param:
            def _sd_override_attributes(obj: Any, sd_customer_queue_param_name: str | None) -> Any:
                if isinstance(obj, dict):
                    if "Parameters" in obj and isinstance(obj["Parameters"], dict):
                        attrs = obj["Parameters"].get("Attributes")
                        if isinstance(attrs, dict):
                            for key, param_name in queue_params.items():
                                if key in attrs:
                                    attrs[key] = f"{{{{resolve:ssm:{param_name}}}}}"
                            if "EmergencyWeatherModule" in attrs:
                                attrs["EmergencyWeatherModule"] = f"{{{{resolve:ssm:{module_params['emergency']}}}}}"
                            if "BroadcastModule" in attrs:
                                attrs["BroadcastModule"] = f"{{{{resolve:ssm:{module_params['broadcast']}}}}}"
                            if "MainMenuBot" in attrs:
                                attrs["MainMenuBot"] = f"{{{{resolve:ssm:{lex_sd_main_menu_param}}}}}"
                            # Only inject Service Desk Customer Queue reference when we have the param name
                            if sd_customer_queue_param_name and "OCFOSDCustomerQueue" in attrs:
                                attrs["OCFOSDCustomerQueue"] = f"{{{{resolve:ssm:{sd_customer_queue_param_name}}}}}"
                            # Inject CallbackLexBot for Service Desk Customer Queue flow and others
                            if "CallbackLexBot" in attrs and lex_sd_main_menu_param:
                                attrs["CallbackLexBot"] = f"{{{{resolve:ssm:{lex_sd_main_menu_param}}}}}"
                    return {k: _sd_override_attributes(v, sd_customer_queue_param_name) for k, v in obj.items()}
                if isinstance(obj, list):
                    return [_sd_override_attributes(v, sd_customer_queue_param_name) for v in obj]
                return obj
            # Helper: override prompt ARNs in Customer Queue flow
            def _override_prompt_arn(data: Dict[str, Any]) -> Dict[str, Any]:
                def _walk(o: Any) -> Any:
                    if isinstance(o, dict):
                        if "PromptId" in o and isinstance(o["PromptId"], str) and "/prompt/" in o["PromptId"]:
                            o["PromptId"] = f"{{{{resolve:ssm:{prompt_shortmusic_param}}}}}"
                        return {k: _walk(v) for k, v in o.items()}
                    if isinstance(o, list):
                        return [_walk(v) for v in o]
                    if isinstance(o, str) and o.startswith("arn:aws:connect:") and "/prompt/" in o:
                        return f"{{{{resolve:ssm:{prompt_shortmusic_param}}}}}"
                    return o
                return _walk(data)

            # Apply attribute overrides (including CallbackLexBot) before prompt replacement
            sd_cq_data = copy.deepcopy(sd_customer_queue_flow_template)
            sd_cq_data = _sd_override_attributes(sd_cq_data, None)
            sd_cq_content = json.dumps(_override_prompt_arn(sd_cq_data))

            sd_customer_queue = connect.CfnContactFlow(
                self,
                "ServiceDeskCustomerQueueFlow",
                instance_arn=instance_arn,
                name=f"{project}-{environment_name}-OCFO-Service-Desk-Customer-Queue",
                description="Service Desk customer queue flow",
                state="ACTIVE",
                type="CUSTOMER_QUEUE",
                content=sd_cq_content,
            )

            sd_customer_queue_param = ssm.StringParameter(
                self,
                "SdCustomerQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/flow/sd/customer-queue",
                string_value=sd_customer_queue.attr_contact_flow_arn,
            )

            # (moved _sd_override_attributes definition above)

            def _sd_normalize_actions(data: Dict[str, Any], *, is_main_flow: bool) -> Dict[str, Any]:
                actions = data.get("Actions")
                if not isinstance(actions, list):
                    return data
                for action in actions:
                    if not isinstance(action, dict):
                        continue
                    params = action.get("Parameters")
                    if not isinstance(params, dict):
                        continue

                    if "LambdaFunctionARN" in params:
                        params["LambdaFunctionARN"] = f"{{{{resolve:ssm:{vip_lambda_param if is_main_flow else zendesk_lambda_param}}}}}"

                    qid = params.get("QueueId")
                    if isinstance(qid, str) and qid.startswith("arn:aws:connect:"):
                        identifier = action.get("Identifier", "")
                        if identifier in ("8092015e-1fb9-4cb8-bd9f-04ab7f4c8e3d",):
                            params["QueueId"] = "$.Attributes.OCFO_SD_EquipmentRequest"
                        elif identifier in ("f26c2535-b40c-4d9c-89af-116bd00f2ba3",):
                            params["QueueId"] = "$.Attributes.OCFO_SD_VPNQuery"
                        elif identifier in ("a61a3833-577c-4662-a13c-119011be762c",):
                            params["QueueId"] = "$.Attributes.OCFO_SD_ApplicationRequest"
                        elif identifier in ("d6691c01-1dc1-4191-a44c-5ef569ff5c89",):
                            params["QueueId"] = "$.Attributes.OCFO_SD_OtherRequests"
                        elif identifier == "Status Check Queue" and "OCFO_SD_StatusCheck" in queue_params:
                            params["QueueId"] = f"{{{{resolve:ssm:{queue_params['OCFO_SD_StatusCheck']}}}}}"

                    ev = params.get("EventHooks")
                    if isinstance(ev, dict) and "CustomerQueue" in ev:
                        ev["CustomerQueue"] = f"{{{{resolve:ssm:{sd_customer_queue_param.parameter_name}}}}}"

                    if "FlowModuleId" in params:
                        identifier = action.get("Identifier", "")
                        params["FlowModuleId"] = (
                            f"{{{{resolve:ssm:{module_params['broadcast']}/id}}}}" if "Broadcast" in identifier else f"{{{{resolve:ssm:{module_params['emergency']}/id}}}}"
                        )

                    if is_main_flow and "ContactFlowId" in params:
                        params["ContactFlowId"] = f"{{{{resolve:ssm:{sd_status_check_flow_param.parameter_name}}}}}"

                return data

            # Build Status Check flow first
            status_data = copy.deepcopy(sd_status_check_flow_template)
            status_data = _sd_override_attributes(status_data, sd_customer_queue_param.parameter_name)
            status_data = _sd_normalize_actions(status_data, is_main_flow=False)
            status_content = json.dumps(status_data)

            sd_status_flow = connect.CfnContactFlow(
                self,
                "ServiceDeskStatusCheckFlow",
                instance_arn=instance_arn,
                name=f"{project}-{environment_name}-OCFO-OCIO-SD-SelfService-StatusCheck",
                description="Service Desk Self Service Status Check",
                state="ACTIVE",
                type="CONTACT_FLOW",
                content=status_content,
            )
            sd_status_check_flow_param = ssm.StringParameter(
                self,
                "SdStatusCheckFlowParam",
                parameter_name=f"/connect/{project}/{environment_name}/flow/sd/statuscheck",
                string_value=sd_status_flow.attr_contact_flow_arn,
            )

            # Build Main flow
            main_data = copy.deepcopy(sd_main_flow_template)
            # Replace HoursOfOperationId with OCIO hours ID
            def _sd_override_hours_id(obj: Any) -> Any:
                if isinstance(obj, dict):
                    if "Parameters" in obj and isinstance(obj["Parameters"], dict) and "HoursOfOperationId" in obj["Parameters"]:
                        obj["Parameters"]["HoursOfOperationId"] = f"{{{{resolve:ssm:{ocio_hours_id_param}}}}}"
                    return {k: _sd_override_hours_id(v) for k, v in obj.items()}
                if isinstance(obj, list):
                    return [_sd_override_hours_id(v) for v in obj]
                return obj
            main_data = _sd_override_hours_id(main_data)
            main_data = _sd_override_attributes(main_data, sd_customer_queue_param.parameter_name)
            main_data = _sd_normalize_actions(main_data, is_main_flow=True)
            main_content = json.dumps(main_data)

            sd_main_flow = connect.CfnContactFlow(
                self,
                "ServiceDeskMainFlow",
                instance_arn=instance_arn,
                name=f"{project}-{environment_name}-OCFO-OCIO-Service-Desk-Flow",
                description="Service Desk Main Flow",
                state="ACTIVE",
                type="CONTACT_FLOW",
                content=main_content,
            )
            ssm.StringParameter(
                self,
                "SdMainFlowParam",
                parameter_name=f"/connect/{project}/{environment_name}/flow/sd/main",
                string_value=sd_main_flow.attr_contact_flow_arn,
            )
