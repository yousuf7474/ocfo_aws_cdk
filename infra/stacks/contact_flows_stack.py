import copy
import json
from typing import Any, Dict

import aws_cdk as cdk
from aws_cdk import Stack, aws_connect as connect, aws_ssm as ssm


def replace_values(obj: Any, mapping: Dict[str, str]) -> Any:
    """Replace hardcoded ARNs with SSM parameter references."""
    if isinstance(obj, dict):
        return {k: replace_values(v, mapping) for k, v in obj.items()}
    if isinstance(obj, list):
        return [replace_values(v, mapping) for v in obj]
    if isinstance(obj, str):
        # Do not mutate already-resolved SSM dynamic references
        if "{{resolve:ssm:" in obj:
            return obj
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
        lambda_params_by_name: Dict[str, str] | None = None,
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
        extra_flows: Dict[str, tuple[Dict[str, Any], str]] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        instance_arn = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "InstanceIdParam",
            parameter_name=connect_instance_arn_ssm_param,
            simple_name=False,
        ).string_value

        # Build comprehensive mapping from hard-coded ARNs in JSON to SSM dynamic refs
        # Based on README.md documentation of all ARNs used in flows
        arn_mapping: Dict[str, str] = {}

        # Lambda Functions - map by function name pattern
        if lambda_params_by_name:
            arn_mapping["arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-faq-content-retrieval-function"] = lambda_params_by_name.get("faq-content-retrieval-function", lambda_arn_param or "")
            arn_mapping["arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-vip-check-lambda"] = lambda_params_by_name.get("vip-check-lambda", lambda_arn_param or "")
            arn_mapping["arn:aws:lambda:us-west-2:648867426675:function:connect-qic-dynamic-agent"] = lambda_params_by_name.get("connect-qic-dynamic-agent", lambda_arn_param or "")
            arn_mapping["arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-zendesk-ticket-status-check-lambda"] = lambda_params_by_name.get("zendesk-ticket-status-check-lambda", lambda_arn_param or "")
            arn_mapping["arn:aws:lambda:us-west-2:648867426675:function:ocfo-prompts-lambda"] = lambda_params_by_name.get("ocfo-prompts-lambda", lambda_arn_param or "")

        # Lex V2 Bot Aliases - map all known Lex bot ARNs
        if lex_params:
            # CCU Main Menu Bots
            arn_mapping["arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/NTOMK17ZY1"] = lex_params.get("lex_ccu_main_menu", lex_params.get("arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/NTOMK17ZY1", ""))
            arn_mapping["arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/OMUBGBAB0S"] = lex_params.get("lex_ccu_main_menu_es", lex_params.get("arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/OMUBGBAB0S", ""))
            # CCU FAQ Bots
            arn_mapping["arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/QJ3ZE2YYKV"] = lex_params.get("lex_ccu_faq_alias", lex_params.get("arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/QJ3ZE2YYKV", ""))
            arn_mapping["arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/JEBWUMGF05"] = lex_params.get("lex_ccu_faq_es_alias", lex_params.get("lex_ccu_faq_alias", ""))
            # Language Selection Bot
            arn_mapping["arn:aws:lex:us-west-2:648867426675:bot-alias/J0UZRSYJYF/0VHJUWHX1Z"] = lex_params.get("lex_language_selection", lex_params.get("lex_ccu_main_menu_es", ""))
            # OFT Lex Bot
            arn_mapping["arn:aws:lex:us-west-2:648867426675:bot-alias/GMDZOTMTJI/W2PGSZTMBW"] = lex_params.get("lex_oft_menu_alias", lex_params.get("arn:aws:lex:us-west-2:648867426675:bot-alias/GMDZOTMTJI/W2PGSZTMBW", ""))
            # Service Desk Bots
            arn_mapping["arn:aws:lex:us-west-2:648867426675:bot-alias/WONQ6G3M35/I4TAFD7TDM"] = lex_params.get("lex_sd_main_menu", lex_sd_main_menu_param or "")
            arn_mapping["arn:aws:lex:us-west-2:648867426675:bot-alias/FVQ3ZTNMMO/YFQUZQ3VCV"] = lex_params.get("lex_sd_vip_alias", lex_sd_main_menu_param or "")
            # Callback Bot
            arn_mapping["arn:aws:lex:us-west-2:648867426675:bot-alias/T2IBMPC1MG/B5BLWZELJS"] = lex_params.get("lex_callback_alias", lex_sd_main_menu_param or "")

        # Wisdom Assistant ARN mapping
        if wisdom_assistant_param:
            arn_mapping["arn:aws:wisdom:us-west-2:648867426675:assistant/cbff5dd7-cdbe-4dbd-809c-51c71dc1599d"] = wisdom_assistant_param

        # Hours of Operation - map by name patterns
        arn_mapping["OFT-Unclaimed Property"] = hours_params.get("oft", "")
        arn_mapping["CCU-Central Collection Unit"] = hours_params.get("ccu", "")
        arn_mapping["Service Desk"] = ocio_hours_id_param or ""
        # Map full ARN patterns for hours (if they appear in JSON)
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/4ffbeac6-f33c-4edb-9082-a05db3bc255b"] = hours_params.get("ccu", "")
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/5833173c-bb16-4143-a250-48464d89120c"] = hours_params.get("oft", "")
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/abb170c0-dde8-46bd-8349-1be9205752f8"] = ocio_hours_id_param or ""
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/1b824d7b-0a3a-4fca-9e5e-6ba2141ee81e"] = hours_params.get("oft_callback", "")

        # Flow Modules - map by name patterns and full ARNs
        arn_mapping["BroadcastModule"] = module_params.get("broadcast", "")
        arn_mapping["Emergency-Weather Module"] = module_params.get("emergency", "")
        arn_mapping["EmergencyWeatherModule"] = module_params.get("emergency", "")
        arn_mapping["SMSModule"] = module_params.get("sms", "")
        # Map full module ARNs
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/41a60df2-de61-4413-a2b8-cac624966270"] = module_params.get("broadcast", "")
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/7dab7330-21c1-4e20-994f-bb48bbdd3316"] = module_params.get("emergency", "")
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/add9614d-2b07-433c-85bf-cdd79807e288"] = module_params.get("sms", "")

        # Contact Flow ARNs (legacy flow IDs)
        arn_mapping["a544fe98-c7a5-4db1-b8bb-7917f9ee50b1"] = inqueue_param  # OFT legacy OCFOCustomerQueue flow id
        arn_mapping["90e43bb1-6616-4230-ab74-9215e4fe8011"] = inqueue_param  # CCU legacy OCFOCustomerQueue flow id
        arn_mapping["5f9e2722-6f32-4d04-a99f-6120176803d8"] = inqueue_param  # Service Desk Customer Queue flow id
        arn_mapping["507ff117-48cb-4617-8d82-f238dcb308c5"] = inqueue_param  # Status Check flow id
        arn_mapping["445840ca-a602-445e-9f37-0077dacf2733"] = survey_flow_param or ""  # Survey flow id
        # Map full contact flow ARNs
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/90e43bb1-6616-4230-ab74-9215e4fe8011"] = inqueue_param
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/a544fe98-c7a5-4db1-b8bb-7917f9ee50b1"] = inqueue_param
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/5f9e2722-6f32-4d04-a99f-6120176803d8"] = inqueue_param
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/507ff117-48cb-4617-8d82-f238dcb308c5"] = inqueue_param
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/445840ca-a602-445e-9f37-0077dacf2733"] = survey_flow_param or ""

        # Queue ARNs - map all queue ARNs from README
        for queue_name, queue_param in queue_params.items():
            if queue_name != "OCFOCustomerQueue":  # This is handled separately
                # Best-effort: explicitly map any known hardcoded queue ARNs that appear in source JSONs
                # This ensures they are replaced even when embedded under Attributes or stray strings.
                # OFT callback queue (commonly embedded under Attributes in templates)
                if queue_name == "OFT_UnclaimedProperty_CallbackQueue":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/58ec3f5c-3296-42e9-9995-56d56429a301"] = queue_param
                # Optional: map common CCU/OFT/SD queues if they appear verbatim in legacy JSONs
                if queue_name == "CarBootQueue":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/85ce88c4-8ef7-4696-acd7-e2cef7fa08a3"] = queue_param
                if queue_name == "DMVQueue":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/73487929-0309-4903-8948-9d994849d62b"] = queue_param
                if queue_name == "HarrisQueue":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/8795ba1f-1df2-4379-a2fa-f3edf983aa31"] = queue_param
                if queue_name == "OtherQueue":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/7b993cac-2ac1-47ed-a200-df268b515d7c"] = queue_param
                if queue_name == "SearchQueue":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/ab35bee3-2e50-4120-ae1b-1b9d2c2e0eff"] = queue_param
                if queue_name == "ClaimsPropertyQueue":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/a2b18e0b-aa93-4f4f-84cd-584669928683"] = queue_param
                if queue_name == "HolderReportQueue":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/c5cee1ed-9692-476e-8a3d-5053978c3822"] = queue_param
                if queue_name == "AuditLetterQueue":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/f115e198-eb8e-425e-9e25-e0f023679326"] = queue_param
                if queue_name == "OtherLettersQueue":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/9c0d2d86-f986-44e4-976b-b7fd0553f66a"] = queue_param
                if queue_name == "OCFO_SD_ApplicationRequest":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/f87f6aba-7775-409e-ac3c-3941d8cd458c"] = queue_param
                if queue_name == "OCFO_SD_EquipmentRequest":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/2c8bb91b-3345-4586-b3a9-7051eb44d24d"] = queue_param
                if queue_name == "OCFO_SD_OtherRequests":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/81a3fd0b-a932-4ea9-909e-e5105052e115"] = queue_param
                if queue_name == "OCFO_SD_VIPQueue":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/fcef8b6a-2b56-440a-af39-e6e24aec0bee"] = queue_param
                if queue_name == "OCFO_SD_VPNQuery":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/0b04380b-1e3b-4861-b509-6b1b4bc2997f"] = queue_param
                if queue_name == "OCFO_SD_StatusCheck":
                    arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/9336cd06-e052-4dbc-a205-f7ca3f49a0e9"] = queue_param

        # Prompt ARNs - map prompt ARNs
        if prompt_shortmusic_param:
            arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/prompt/6655b5ac-bae7-4312-87a5-0e3aa5c4d402"] = prompt_shortmusic_param
            arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/prompt/4b363246-983d-43b0-a9f0-3164c3898abf"] = prompt_shortmusic_param

        # Define helper functions for processing flow templates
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
                        if "SMSModule" in attrs and "sms" in module_params:
                            attrs["SMSModule"] = f"{{{{resolve:ssm:{module_params['sms']}}}}}"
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

        def _normalize_actions(data: Dict[str, Any], *, allow_input_timeout_error: bool) -> Dict[str, Any]:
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
                        # Map to correct module ID param based on identifier hint
                        ident_lower = identifier.lower()
                        if "broadcast" in ident_lower:
                            params["FlowModuleId"] = f"{{{{resolve:ssm:{module_params['broadcast']}/id}}}}"
                        elif "sms" in ident_lower and "sms" in module_params:
                            params["FlowModuleId"] = f"{{{{resolve:ssm:{module_params['sms']}/id}}}}"
                        else:
                            params["FlowModuleId"] = f"{{{{resolve:ssm:{module_params['emergency']}/id}}}}"

                    # Replace LambdaFunctionARN with per-function SSM param if available, otherwise fallback to single param
                    if "LambdaFunctionARN" in params:
                        val = params.get("LambdaFunctionARN")
                        # Try to parse a function name from ARN
                        fn_name: str | None = None
                        if isinstance(val, str) and val.startswith("arn:aws:lambda:"):
                            m = re.search(r"arn:aws:lambda:[^:]+:\d+:function:([A-Za-z0-9-_]+)", val)
                            if m:
                                fn_name = m.group(1)
                        # If not ARN, keep existing unless we have a generic single param to inject
                        if fn_name and lambda_params_by_name:
                            # Normalize by stripping project-environment prefix when present; the flows may contain fully-qualified names
                            pe_prefix = f"{project}-{environment_name}-"
                            if fn_name.startswith(pe_prefix):
                                base = fn_name[len(pe_prefix) :]
                            else:
                                base = fn_name
                            target_param = lambda_params_by_name.get(base)
                            if target_param:
                                params["LambdaFunctionARN"] = f"{{{{resolve:ssm:{target_param}}}}}"
                        elif lambda_arn_param:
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
            # Also normalize StartAction to point to the sanitized identifier
            if isinstance(data.get("StartAction"), str):
                start_id = data["StartAction"]
                if start_id in id_map:
                    data["StartAction"] = id_map[start_id]
                metadata = data.get("Metadata")
                if isinstance(metadata, dict):
                    action_meta = metadata.get("ActionMetadata")
                    if isinstance(action_meta, dict):
                        remapped_meta: Dict[str, Any] = {}
                        for raw_key, meta in action_meta.items():
                            new_key = id_map.get(str(raw_key), raw_key)
                            if isinstance(meta, dict):
                                meta = copy.deepcopy(meta)
                                if "children" in meta and isinstance(meta["children"], list):
                                    meta["children"] = [
                                        id_map.get(str(child), child) for child in meta["children"]
                                    ]
                                if "fragments" in meta and isinstance(meta["fragments"], dict):
                                    meta["fragments"] = {
                                        frag_key: id_map.get(str(target), target)
                                        for frag_key, target in meta["fragments"].items()
                                    }
                            remapped_meta[new_key] = meta
                        metadata["ActionMetadata"] = remapped_meta
            # Third pass: enforce required properties and missing errors
            for action in actions:
                if not isinstance(action, dict):
                    continue
                params = action.get("Parameters")
                trans = action.get("Transitions")
                if not isinstance(trans, dict):
                    continue
                # Helper to add an error entry when absent
                def _ensure_error(err_type: str) -> None:
                    errs = trans.get("Errors")
                    if not isinstance(errs, list):
                        errs = []
                    exists = any(isinstance(e, dict) and e.get("ErrorType") == err_type for e in errs)
                    if not exists:
                        fallback: str | None = None
                        na = trans.get("NextAction")
                        if isinstance(na, str):
                            fallback = na
                        if fallback is None:
                            conds = trans.get("Conditions")
                            if isinstance(conds, list) and conds:
                                first = conds[0]
                                if isinstance(first, dict) and isinstance(first.get("NextAction"), str):
                                    fallback = first["NextAction"]
                        if fallback:
                            errs.append({"NextAction": fallback, "ErrorType": err_type})
                    trans["Errors"] = errs
                a_type = action.get("Type")
                # Participant input blocks must include a prompt/text.
                # Only add InputValidation when StoreInput is True (menus with StoreInput False don't allow it).
                if a_type in ("GetParticipantInput", "GetCustomerInput"):
                    if isinstance(params, dict):
                        # Minimal prompt text if missing
                        if not any(k in params for k in ("PromptId", "Text", "SSML", "Media")):
                            params["Text"] = "Please enter or say your selection."
                        # Add minimal validation only when StoreInput is True
                        store_input = params.get("StoreInput")
                        if str(store_input).lower() == "true" and (
                            "InputValidation" not in params or not isinstance(params["InputValidation"], dict)
                        ):
                            params["InputValidation"] = {"CustomValidation": {"MaximumLength": "20"}}
                    # Ensure required errors for input actions (regardless of StoreInput)
                    _ensure_error("NoMatchingError")
                    has_time_limit = isinstance(params, dict) and params.get("InputTimeLimitSeconds") not in (None, "")
                    store_allows_timeout = str(store_input).lower() != "true"
                    supports_timeout_error = allow_input_timeout_error and store_allows_timeout and has_time_limit
                    if supports_timeout_error:
                        _ensure_error("InputTimeLimitExceeded")
                    else:
                        errs = trans.get("Errors")
                        if isinstance(errs, list):
                            errs = [
                                e
                                for e in errs
                                if not (isinstance(e, dict) and e.get("ErrorType") == "InputTimeLimitExceeded")
                            ]
                            trans["Errors"] = errs
                # Transfer to queue must include specific errors
                if a_type in ("TransferContactToQueue",):
                    _ensure_error("QueueAtCapacity")
                    _ensure_error("NoMatchingError")
                # Any Invoke flow with hardcoded external ARN should be redirected to a safe local flow
                if isinstance(params, dict) and "ContactFlowId" in params:
                    cfid = params.get("ContactFlowId")
                    if isinstance(cfid, str) and cfid.startswith("arn:aws:connect:") and not cfid.startswith("{{resolve:ssm:"):
                        # Default to in-queue flow as a safe local target
                        params["ContactFlowId"] = f"{{{{resolve:ssm:{inqueue_param}}}}}"
                # For any action type other than the legacy GetCustomerInput, prune InputTimeLimitExceeded (unsupported)
            return data

        def _strip_metadata_audio(obj: Any) -> Any:
            """
            Remove Metadata.ActionMetadata.*.audio arrays to avoid Connect API
            attempting to validate 'id' values there (which are editor-only).
            Dynamic SSM references are not accepted for those metadata IDs.
            """
            if isinstance(obj, dict):
                # If we are inside an action metadata block, drop the "audio" key
                if "audio" in obj and isinstance(obj["audio"], list):
                    obj = {k: v for k, v in obj.items() if k != "audio"}
                return {k: _strip_metadata_audio(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [_strip_metadata_audio(v) for v in obj]
            return obj

        # Optionally create CCU Customer Queue flow from template and publish its ARN to SSM
        ccu_customer_queue_param = None
        if ccu_customer_queue_flow_template is not None and prompt_shortmusic_param is not None:
            # Deep copy template to avoid mutating original
            ccu_cq_data = copy.deepcopy(ccu_customer_queue_flow_template)
            
            # Replace ARNs using comprehensive mapping
            ccu_cq_data = replace_values(ccu_cq_data, arn_mapping)
            # Also replace any Attributes map entries (queues/modules/lex) using SSM params
            # This handles cases where the template seeds queue ARNs into Attributes.
            ccu_cq_data = _override_attribute_arns(ccu_cq_data)
            
            # Apply structure-aware overrides for prompts, Lex bots, etc.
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
            
            ccu_cq_data = _override_prompt_arn_ccu(ccu_cq_data)
            
            # Normalize actions and strip metadata
            ccu_cq_data = _normalize_actions(ccu_cq_data, allow_input_timeout_error=True)
            ccu_cq_data = _strip_metadata_audio(ccu_cq_data)
            
            ccu_cq_content = json.dumps(ccu_cq_data)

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
            
            # Update arn_mapping with the newly created customer queue param for use in other flows
            arn_mapping["90e43bb1-6616-4230-ab74-9215e4fe8011"] = ccu_customer_queue_param.parameter_name
            arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/90e43bb1-6616-4230-ab74-9215e4fe8011"] = ccu_customer_queue_param.parameter_name

        # Optionally create OFT Customer Queue flow from template and publish its ARN to SSM
        oft_customer_queue_param = None
        if oft_customer_queue_flow_template is not None and prompt_shortmusic_param is not None and lex_params is not None:
            # Deep copy template to avoid mutating original
            oft_cq_data = copy.deepcopy(oft_customer_queue_flow_template)
            
            # Replace ARNs using comprehensive mapping
            oft_cq_data = replace_values(oft_cq_data, arn_mapping)
            # Replace any Attributes map entries (e.g., OFT_UnclaimedProperty_CallbackQueue) with SSM params
            oft_cq_data = _override_attribute_arns(oft_cq_data)
            
            # Apply structure-aware overrides for prompts, Lex bots, etc.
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

            oft_cq_data = _override_prompt_and_lex_oft(oft_cq_data)
            
            # Normalize actions and strip metadata
            oft_cq_data = _normalize_actions(oft_cq_data, allow_input_timeout_error=True)
            oft_cq_data = _strip_metadata_audio(oft_cq_data)
            
            oft_cq_content = json.dumps(oft_cq_data)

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
            
            # Update arn_mapping with the newly created customer queue param for use in other flows
            arn_mapping["a544fe98-c7a5-4db1-b8bb-7917f9ee50b1"] = oft_customer_queue_param.parameter_name
            arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/a544fe98-c7a5-4db1-b8bb-7917f9ee50b1"] = oft_customer_queue_param.parameter_name

        def inject_params(template: Dict[str, Any], hours_key: str) -> str:
            """Inject SSM parameter references into flow template by replacing hardcoded ARNs."""
            # Deep copy to avoid mutating inputs
            data = copy.deepcopy(template)

            # Generic prompt override: replace any direct Connect Prompt ARNs with the standard shortmusic prompt param
            def _override_prompt_arns_generic(o: Any) -> Any:
                if prompt_shortmusic_param is None:
                    return o
                def _walk(v: Any) -> Any:
                    if isinstance(v, dict):
                        if "PromptId" in v and isinstance(v["PromptId"], str) and "/prompt/" in v["PromptId"]:
                            v["PromptId"] = f"{{{{resolve:ssm:{prompt_shortmusic_param}}}}}"
                        return {k: _walk(x) for k, x in v.items()}
                    if isinstance(v, list):
                        return [_walk(x) for x in v]
                    if isinstance(v, str) and v.startswith("arn:aws:connect:") and "/prompt/" in v:
                        return f"{{{{resolve:ssm:{prompt_shortmusic_param}}}}}"
                    return v
                return _walk(o)

            # Apply structure-aware overrides and normalizations
            # 1) Replace ARNs using comprehensive mapping
            data = replace_values(data, arn_mapping)
            # 2) Override hours IDs
            data = _override_hours_ids(data, hours_key)
            # 3) Override attribute ARNs (queues, modules, Lex bots, etc.)
            data = _override_attribute_arns(data)
            # 3b) Replace any prompt ARNs with SSM prompt param (applies to all flows, including extras)
            data = _override_prompt_arns_generic(data)
            # 4) Normalize actions (sanitize identifiers, fix transitions, add required errors)
            data = _normalize_actions(data, allow_input_timeout_error=True)
            # 5) Strip metadata audio arrays
            data = _strip_metadata_audio(data)

            # Return final JSON string content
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
                            if "SMSModule" in attrs and "sms" in module_params:
                                attrs["SMSModule"] = f"{{{{resolve:ssm:{module_params['sms']}}}}}"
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

            # Deep copy template and apply ARN replacements
            sd_cq_data = copy.deepcopy(sd_customer_queue_flow_template)
            
            # Replace ARNs using comprehensive mapping
            sd_cq_data = replace_values(sd_cq_data, arn_mapping)
            
            # Apply attribute overrides (including CallbackLexBot) and prompt replacement
            sd_cq_data = _sd_override_attributes(sd_cq_data, None)
            sd_cq_data = _override_prompt_arn(sd_cq_data)
            sd_cq_data = _normalize_actions(sd_cq_data, allow_input_timeout_error=True)
            sd_cq_data = _strip_metadata_audio(sd_cq_data)
            sd_cq_content = json.dumps(sd_cq_data)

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

            def _sd_normalize_actions(
                data: Dict[str, Any], *, is_main_flow: bool, allow_input_timeout_error: bool
            ) -> Dict[str, Any]:
                actions = data.get("Actions")
                if not isinstance(actions, list):
                    return data
                for action in actions:
                    if not isinstance(action, dict):
                        continue
                    params = action.get("Parameters")
                    if not isinstance(params, dict):
                        continue
                    # Normalize contact flow invocations that point to foreign instances
                    if "ContactFlowId" in params:
                        cfid = params.get("ContactFlowId")
                        ident = action.get("Identifier", "") if isinstance(action.get("Identifier"), str) else ""
                        if isinstance(cfid, str) and cfid.startswith("arn:aws:connect:") and not cfid.startswith("{{resolve:ssm:"):
                            # Avoid circular dependency between SD main/status flows:
                            # For non-main flows (e.g., status), route to generic in-queue flow which already exists.
                            # SD main flow will reference the status-check flow via SSM separately.
                            params["ContactFlowId"] = f"{{{{resolve:ssm:{inqueue_param}}}}}"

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
                        ident_lower = identifier.lower()
                        if "broadcast" in ident_lower:
                            params["FlowModuleId"] = f"{{{{resolve:ssm:{module_params['broadcast']}/id}}}}"
                        elif "sms" in ident_lower and "sms" in module_params:
                            params["FlowModuleId"] = f"{{{{resolve:ssm:{module_params['sms']}/id}}}}"
                        else:
                            params["FlowModuleId"] = f"{{{{resolve:ssm:{module_params['emergency']}/id}}}}"

                    if is_main_flow and "ContactFlowId" in params:
                        # Replace ContactFlowId with SSM parameter reference for status check flow
                        # Note: sd_status_check_flow_param is created after this function runs, so we use a placeholder path
                        cfid = params.get("ContactFlowId")
                        if isinstance(cfid, str) and cfid.startswith("arn:aws:connect:") and not cfid.startswith("{{resolve:ssm:"):
                            target_param_path = f"/connect/{project}/{environment_name}/flow/sd/statuscheck"
                            params["ContactFlowId"] = f"{{{{resolve:ssm:{target_param_path}}}}}"

                    # Normalize error types in transitions
                    trans = action.get("Transitions")
                    if isinstance(trans, dict):
                        errs = trans.get("Errors")
                        # Enforce only minimal properties for participant input actions
                        if action.get("Type") in ("GetParticipantInput", "GetCustomerInput"):
                            # Ensure a prompt exists
                            if isinstance(action.get("Parameters"), dict):
                                p = action["Parameters"]
                                if not any(k in p for k in ("PromptId", "Text", "SSML", "Media")):
                                    p["Text"] = "Please enter or say your selection."
                                # Only add InputValidation when StoreInput is True; menus (StoreInput False) do not allow it
                                if str(p.get("StoreInput")).lower() == "true" and (
                                    "InputValidation" not in p or not isinstance(p["InputValidation"], dict)
                                ):
                                    p["InputValidation"] = {"CustomValidation": {"MaximumLength": "20"}}
                            has_time_limit = bool(
                                isinstance(action.get("Parameters"), dict)
                                and action["Parameters"].get("InputTimeLimitSeconds")
                            )
                            store_input = (
                                action.get("Parameters", {}).get("StoreInput") if isinstance(action.get("Parameters"), dict) else None
                            )
                            store_allows_timeout = str(store_input).lower() != "true"
                            supports_timeout_error = allow_input_timeout_error and store_allows_timeout and has_time_limit
                            # Ensure a baseline NoMatchingError transition (other errors differ by block/version)
                            if not isinstance(errs, list):
                                errs = []
                            def _has(t: str) -> bool:
                                return any(isinstance(e, dict) and e.get("ErrorType") == t for e in errs)
                            def _fallback() -> str | None:
                                na = trans.get("NextAction")
                                if isinstance(na, str):
                                    return na
                                conds = trans.get("Conditions")
                                if isinstance(conds, list) and conds:
                                    first = conds[0]
                                    if isinstance(first, dict) and isinstance(first.get("NextAction"), str):
                                        return first["NextAction"]
                                return None
                            fb = _fallback()
                            if fb and not _has("NoMatchingError"):
                                errs.append({"NextAction": fb, "ErrorType": "NoMatchingError"})
                            if supports_timeout_error and fb and not _has("InputTimeLimitExceeded"):
                                errs.append({"NextAction": fb, "ErrorType": "InputTimeLimitExceeded"})
                            elif not supports_timeout_error and isinstance(errs, list):
                                errs = [
                                    e
                                    for e in errs
                                    if not (isinstance(e, dict) and e.get("ErrorType") == "InputTimeLimitExceeded")
                                ]
                            trans["Errors"] = errs
                        # TransferContactToQueue must include QueueAtCapacity and NoMatchingError
                        if action.get("Type") in ("TransferContactToQueue",):
                            if not isinstance(errs, list):
                                errs = []
                            def _has2(t: str) -> bool:
                                return any(isinstance(e, dict) and e.get("ErrorType") == t for e in errs)
                            fb = trans.get("NextAction") if isinstance(trans.get("NextAction"), str) else None
                            for t in ("QueueAtCapacity", "NoMatchingError"):
                                if fb and not _has2(t):
                                    errs.append({"NextAction": fb, "ErrorType": t})
                            trans["Errors"] = errs

                return data

            # Build Status Check flow first
            # Deep copy template and apply ARN replacements
            status_data = copy.deepcopy(sd_status_check_flow_template)
            
            # Replace ARNs using comprehensive mapping
            status_data = replace_values(status_data, arn_mapping)
            
            # Apply attribute overrides and normalization
            status_data = _sd_override_attributes(status_data, sd_customer_queue_param.parameter_name)
            status_data = _sd_normalize_actions(status_data, is_main_flow=False, allow_input_timeout_error=True)
            status_data = _strip_metadata_audio(status_data)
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
            # Deep copy template and apply ARN replacements
            main_data = copy.deepcopy(sd_main_flow_template)
            
            # Replace ARNs using comprehensive mapping
            main_data = replace_values(main_data, arn_mapping)
            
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
            main_data = _sd_normalize_actions(main_data, is_main_flow=True, allow_input_timeout_error=True)
            main_data = _strip_metadata_audio(main_data)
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

        # Optional generic extra flows from deploy stage
        if extra_flows:
            for flow_key, (template_obj, flow_type) in extra_flows.items():
                # Skip specific flows that must not be deployed via this stack
                # Requested removal: OCIO-SD-Zendesk-Ticket-Creation-Flow
                if isinstance(flow_key, str) and ("zendesk-ticket-creation" in flow_key.lower() or flow_key == "OCIO-SD-Zendesk-Ticket-Creation-Flow"):
                    continue
                safe_name = "".join([c for c in flow_key if c.isalnum() or c in ("-", "_")]).strip()
                if not safe_name:
                    continue
                content = inject_params(template_obj, "ccu" if "CCU" in flow_key.upper() else ("oft" if "OFT" in flow_key.upper() else "ccu"))
                cf = connect.CfnContactFlow(
                    self,
                    f"ExtraFlow{safe_name.replace('-', '').replace('_', '')}",
                    instance_arn=instance_arn,
                    name=f"{project}-{environment_name}-{safe_name}",
                    description=f"Imported contact flow {flow_key}",
                    state="ACTIVE",
                    type=flow_type,
                    content=content,
                )
                ssm.StringParameter(
                    self,
                    f"ExtraFlow{safe_name.replace('-', '').replace('_', '')}Param",
                    parameter_name=f"/connect/{project}/{environment_name}/flow/{safe_name.lower()}",
                    string_value=cf.attr_contact_flow_arn,
                )
