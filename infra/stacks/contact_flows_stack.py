from typing import Any, Dict

import aws_cdk as cdk
from aws_cdk import Stack, aws_connect as connect, aws_ssm as ssm

try:
    from infra.flows import (
        AttributeRewriteConfig,
        FlowBuildConfig,
        FlowContext,
        FlowFactory,
        PipelineOptions,
        TokenRegistry,
    )
    from infra.flows.utils import as_ssm_ref
except ModuleNotFoundError as exc:
    if getattr(exc, "name", "") != "infra":
        raise
    from flows import (  # type: ignore[no-redef]
        AttributeRewriteConfig,
        FlowBuildConfig,
        FlowContext,
        FlowFactory,
        PipelineOptions,
        TokenRegistry,
    )
    from flows.utils import as_ssm_ref  # type: ignore[no-redef]

try:
    from config.project_profiles import FlowFeatureSet
except ImportError:
    from infra.config.project_profiles import FlowFeatureSet  # type: ignore


class ContactFlowsStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn_ssm_param: str,
        domain: str,
        flow_origin_paths: Dict[str, str],
        ccu_flow_template: Dict[str, Any],
        oft_flow_template: Dict[str, Any],
        ccu_customer_queue_flow_template: Dict[str, Any] | None = None,
        oft_customer_queue_flow_template: Dict[str, Any] | None = None,
        flow_features: FlowFeatureSet | None = None,
        hours_params: Dict[str, str],
        queue_params: Dict[str, str],
        module_params: Dict[str, str],
        inqueue_param: str,
        lambda_arn_param: str | None = None,
        lambda_params_by_name: Dict[str, str] | None = None,
        lex_arn_params: Dict[str, str] | None = None,
        lex_attribute_params: Dict[str, str] | None = None,
        survey_flow_param: str | None = None,
        # Optional Service Desk (OCIO) flows and params
        sd_main_flow_template: Dict[str, Any] | None = None,
        sd_status_check_flow_template: Dict[str, Any] | None = None,
        sd_customer_queue_flow_template: Dict[str, Any] | None = None,
        ocio_hours_id_param: str | None = None,
        vip_lambda_param: str | None = None,
        zendesk_lambda_param: str | None = None,
        prompt_shortmusic_param: str | None = None,
        extra_flows: Dict[str, tuple[Dict[str, Any], str, str | None]] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        features = flow_features or FlowFeatureSet()
        normalized_flow_origins = {k: v.replace("\\", "/") for k, v in (flow_origin_paths or {}).items()}
        expected_flow_prefix = f"connect_flows/{domain}".replace("\\", "/")

        def _enforce_flow_origin(flow_key: str) -> None:
            rel_path = normalized_flow_origins.get(flow_key)
            if not rel_path:
                raise ValueError(
                    f"Flow '{flow_key}' was not registered for domain '{domain}'. "
                    "Ensure deploy_stage only passes flows from the correct folder."
                )
            if not rel_path.startswith(f"{expected_flow_prefix}/"):
                raise ValueError(
                    f"Flow '{flow_key}' originates from '{rel_path}', which is outside connect_flows/{domain}. "
                    "Cross-domain deployments are not permitted."
                )
        extra_flows = dict(extra_flows or {})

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
        if lex_arn_params:
            for arn, param_name in lex_arn_params.items():
                if param_name:
                    arn_mapping[arn] = param_name

        # Hours of Operation - map by name patterns
        arn_mapping["OFT-Unclaimed Property"] = hours_params.get("oft", "")
        arn_mapping["CCU-Central Collection Unit"] = hours_params.get("ccu", "")
        arn_mapping["Service Desk"] = ocio_hours_id_param or ""
        arn_mapping["CCU-Central Collection Unit - CallBack"] = hours_params.get("ccu_callback", "")
        arn_mapping["Service Desk Callback Hours"] = hours_params.get("sd_callback", "")
        arn_mapping["Service Desk - Callback"] = hours_params.get("sd_callback", "")
        # Map full ARN patterns for hours (if they appear in JSON)
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/4ffbeac6-f33c-4edb-9082-a05db3bc255b"] = hours_params.get("ccu", "")
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/5833173c-bb16-4143-a250-48464d89120c"] = hours_params.get("oft", "")
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/abb170c0-dde8-46bd-8349-1be9205752f8"] = ocio_hours_id_param or ""
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/1b824d7b-0a3a-4fca-9e5e-6ba2141ee81e"] = hours_params.get("oft_callback", "")
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/2e76f0c9-01ad-450f-a1b9-05b7668adb99"] = hours_params.get("ccu_callback", "")
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/19b9141f-5038-46b9-8bd2-d2633a9413f7"] = hours_params.get("sd_callback", "")

        legacy_queue_arn_map: Dict[str, list[str]] = {
            "OFT_UnclaimedProperty_CallbackQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/58ec3f5c-3296-42e9-9995-56d56429a301"
            ],
            "CarBootQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/85ce88c4-8ef7-4696-acd7-e2cef7fa08a3"
            ],
            "DMVQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/73487929-0309-4903-8948-9d994849d62b"
            ],
            "HarrisQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/8795ba1f-1df2-4379-a2fa-f3edf983aa31"
            ],
            "OtherQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/7b993cac-2ac1-47ed-a200-df268b515d7c"
            ],
            "SearchQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/ab35bee3-2e50-4120-ae1b-1b9d2c2e0eff"
            ],
            "ClaimsPropertyQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/a2b18e0b-aa93-4f4f-84cd-584669928683"
            ],
            "HolderReportQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/c5cee1ed-9692-476e-8a3d-5053978c3822"
            ],
            "AuditLetterQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/f115e198-eb8e-425e-9e25-e0f023679326"
            ],
            "OtherLettersQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/9c0d2d86-f986-44e4-976b-b7fd0553f66a"
            ],
            "OCFO_SD_ApplicationRequest": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/f87f6aba-7775-409e-ac3c-3941d8cd458c"
            ],
            "OCFO_SD_EquipmentRequest": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/2c8bb91b-3345-4586-b3a9-7051eb44d24d"
            ],
            "OCFO_SD_OtherRequests": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/81a3fd0b-a932-4ea9-909e-e5105052e115"
            ],
            "OCFO_SD_VIPQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/fcef8b6a-2b56-440a-af39-e6e24aec0bee"
            ],
            "OCFO_SD_VPNQuery": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/0b04380b-1e3b-4861-b509-6b1b4bc2997f"
            ],
            "OCFO_SD_StatusCheck": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/9336cd06-e052-4dbc-a205-f7ca3f49a0e9"
            ],
            "ServiceDeskDefaultQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/bc271416-8a09-478f-8b07-11b729cacb50"
            ],
            "BasicQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/1f3b66e0-dcb3-4240-81b8-21a3d67cf0e3"
            ],
            "DIFSGeneralQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/2835ed56-9737-4b1d-bd73-4474d2f4fef5"
            ],
            "DIFS_CallbackQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/6907384a-570f-4e80-a578-60245196d5c3"
            ],
        }
        for queue_name, param_name in queue_params.items():
            if not param_name:
                continue
            legacy_arns = legacy_queue_arn_map.get(queue_name, [])
            for legacy_arn in legacy_arns:
                arn_mapping[legacy_arn] = param_name
                arn_mapping[legacy_arn.split("/")[-1]] = param_name
            if queue_name == "ServiceDeskDefaultQueue":
                arn_mapping["Service Desk Default Queue"] = param_name
            if queue_name == "BasicQueue":
                arn_mapping["User Authentication Queue"] = param_name

        token_registry = TokenRegistry()
        queue_aliases: Dict[str, str] = dict(queue_params)
        flow_context = FlowContext(
            arn_mapping=arn_mapping,
            queue_params=queue_params,
            module_params=module_params,
            lex_attribute_params=lex_attribute_params,
            default_customer_queue_param=inqueue_param,
            oft_customer_queue_param=None,
            ccu_customer_queue_param=None,
            token_registry=token_registry,
            queue_name_aliases=queue_aliases,
        )
        flow_factory = FlowFactory(scope=self, instance_arn=instance_arn, context=flow_context)

        def _flow_name(suffix: str) -> str:
            return suffix

        def _resolve_hours(hours_key: str | None) -> str | None:
            if not hours_key:
                return None
            return hours_params.get(hours_key)

        def _build_config(
            *,
            flow_key: str,
            flow_type: str,
            description: str,
            hours_key: str | None,
            prompt_param: str | None = prompt_shortmusic_param,
            attribute_config: AttributeRewriteConfig | None = None,
            pipeline_options: PipelineOptions | None = None,
            pre_transforms: tuple = tuple(),
            post_transforms: tuple = tuple(),
            hours_param_override: str | None = None,
        ) -> FlowBuildConfig:
            return FlowBuildConfig(
                logical_name=flow_key,
                flow_type=flow_type,
                description=description,
                hours_param_name=hours_param_override or _resolve_hours(hours_key),
                prompt_param_name=prompt_param,
                attribute_config=attribute_config or AttributeRewriteConfig(),
                pipeline_options=pipeline_options or PipelineOptions(),
                pre_transforms=pre_transforms,
                post_transforms=post_transforms,
            )

        def _safe_flow_key(flow_name: str) -> str:
            return "".join([c for c in flow_name if c.isalnum() or c in ("-", "_")]).strip()

        def _flow_token_name(flow_name: str) -> str:
            base = "".join(ch for ch in flow_name.title() if ch.isalnum())
            return f"{base}Arn"

        def _coerce_flow_spec(flow_tuple: tuple[Any, ...]) -> tuple[Dict[str, Any], str, str | None]:
            if len(flow_tuple) == 2:
                template_obj, flow_type = flow_tuple  # type: ignore[misc]
                return template_obj, flow_type, None
            template_obj, flow_type, hours_key = flow_tuple  # type: ignore[misc]
            return template_obj, flow_type, hours_key

        SD_QUEUE_REDIRECTS = {
            "8092015e-1fb9-4cb8-bd9f-04ab7f4c8e3d": "$.Attributes.OCFO_SD_EquipmentRequest",
            "f26c2535-b40c-4d9c-89af-116bd00f2ba3": "$.Attributes.OCFO_SD_VPNQuery",
            "a61a3833-577c-4662-a13c-119011be762c": "$.Attributes.OCFO_SD_ApplicationRequest",
            "d6691c01-1dc1-4191-a44c-5ef569ff5c89": "$.Attributes.OCFO_SD_OtherRequests",
        }

        def _sd_action_transform(
            *,
            is_main_flow: bool,
            inqueue_param_name: str,
            sd_customer_queue_param_name: str | None,
            queue_params_map: Dict[str, str],
            module_params_map: Dict[str, str],
            vip_lambda_param_name: str | None,
            zendesk_lambda_param_name: str | None,
            status_flow_param_name: str | None,
        ):
            def _transform(data: Dict[str, Any]) -> Dict[str, Any]:
                actions = data.get("Actions")
                if not isinstance(actions, list):
                    return data
                for action in actions:
                    if not isinstance(action, dict):
                        continue
                    params = action.get("Parameters")
                    if not isinstance(params, dict):
                        continue
                    contact_flow_id = params.get("ContactFlowId")
                    if isinstance(contact_flow_id, str) and contact_flow_id.startswith("arn:aws:connect:") and not contact_flow_id.startswith("{{resolve:ssm:"):
                        if is_main_flow and status_flow_param_name:
                            params["ContactFlowId"] = as_ssm_ref(status_flow_param_name)
                        else:
                            params["ContactFlowId"] = as_ssm_ref(inqueue_param_name)
                    if "LambdaFunctionARN" in params:
                        target_param = vip_lambda_param_name if is_main_flow else zendesk_lambda_param_name
                        if target_param:
                            params["LambdaFunctionARN"] = as_ssm_ref(target_param)
                    queue_id = params.get("QueueId")
                    if isinstance(queue_id, str):
                        identifier = str(action.get("Identifier", ""))
                        redirect = SD_QUEUE_REDIRECTS.get(identifier)
                        if redirect:
                            params["QueueId"] = redirect
                        elif identifier == "Status Check Queue":
                            target_param = queue_params_map.get("OCFO_SD_StatusCheck")
                            if target_param:
                                params["QueueId"] = as_ssm_ref(target_param)
                    event_hooks = params.get("EventHooks")
                    if isinstance(event_hooks, dict) and sd_customer_queue_param_name:
                        event_hooks["CustomerQueue"] = as_ssm_ref(sd_customer_queue_param_name)
                    flow_module_id = params.get("FlowModuleId")
                    if isinstance(flow_module_id, str):
                        identifier = str(action.get("Identifier", "")).lower()
                        module_key: str | None = None
                        if "broadcast" in identifier:
                            module_key = "broadcast"
                        elif "sms" in identifier:
                            module_key = "sms"
                        elif "emergency" in identifier:
                            module_key = "emergency"
                        if module_key:
                            module_param = module_params_map.get(module_key)
                            if module_param:
                                params["FlowModuleId"] = as_ssm_ref(f"{module_param}/id")
                return data

            return _transform

        dependency_flow_specs: Dict[str, Dict[str, Any]] = {
            "OCFO-Agent-Whisper-Flow": {
                "flow_type": "CONTACT_FLOW",
                "hours_key": "ccu",
                "legacy_arns": [
                    "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/b51f956e-d914-443b-85c3-08bb9d66363a"
                ],
            },
            "OCFO-CCU-ReferenceNumber-Popup-Flow": {
                "flow_type": "CONTACT_FLOW",
                "hours_key": "ccu",
                "legacy_arns": [
                    "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/64b7fe6e-1209-4363-ac3b-1d346201e096"
                ],
            },
            "OCFO-OFT-Unclaimed-Property-Letter-ID-Popup-Flow": {
                "flow_type": "CONTACT_FLOW",
                "hours_key": "oft",
                "legacy_arns": [
                    "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/283f582d-f830-4258-a2da-ca9607e6ff0f"
                ],
            },
            "OCFO-DIFS-Customer-Queue": {
                "flow_type": "CUSTOMER_QUEUE",
                "hours_key": "ccu",
                "legacy_arns": [
                    "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/b4972278-d905-47f8-89be-2f55e4faa029"
                ],
            },
        }
        if features.dependency_flows:
            dependency_flow_specs = {
                name: spec for name, spec in dependency_flow_specs.items() if name in features.dependency_flows
            }
        else:
            dependency_flow_specs = {}

        dependency_flow_templates: Dict[str, tuple[Dict[str, Any], str, str | None]] = {}
        for dep_name in list(dependency_flow_specs.keys()):
            template_pair = extra_flows.pop(dep_name, None)
            if template_pair:
                dependency_flow_templates[dep_name] = _coerce_flow_spec(template_pair)

        if features.extra_flow_whitelist:
            missing = sorted(
                name for name in features.extra_flow_whitelist if name not in dependency_flow_templates and name not in extra_flows
            )
            if missing:
                raise ValueError(
                    f"Extra flow whitelist for project '{project}' references unknown templates: {', '.join(missing)}"
                )
            extra_flows = {
                name: tpl for name, tpl in extra_flows.items() if name in features.extra_flow_whitelist
            }

        ccu_customer_queue_param_name: str | None = None
        if (
            features.include_ccu_customer_queue
            and ccu_customer_queue_flow_template is not None
            and prompt_shortmusic_param is not None
        ):
            _enforce_flow_origin("OCFO-CCU-Customer-Queue")
            ccu_cq_config = _build_config(
                flow_key="OCFO-CCU-Customer-Queue",
                flow_type="CUSTOMER_QUEUE",
                description="CCU customer queue flow",
                hours_key=None,
            )
            ccu_cq_flow = flow_factory.build_flow(
                logical_id="CcuCustomerQueueFlow",
                template=ccu_customer_queue_flow_template,
                config=ccu_cq_config,
                name=_flow_name("OCFO-CCU-Customer-Queue"),
            )
            ccu_customer_queue_param = flow_factory.publish_parameter(
                logical_id="CcuCustomerQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/flow/ccu/customer-queue",
                value=ccu_cq_flow.attr_contact_flow_arn,
            )
            ccu_customer_queue_param_name = ccu_customer_queue_param.parameter_name
            flow_context.ccu_customer_queue_param = ccu_customer_queue_param_name
            flow_context.add_mapping("90e43bb1-6616-4230-ab74-9215e4fe8011", ccu_customer_queue_param_name)
            flow_context.add_mapping(
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/90e43bb1-6616-4230-ab74-9215e4fe8011",
                ccu_customer_queue_param_name,
            )

        oft_customer_queue_param_name: str | None = None
        if (
            features.include_oft_customer_queue
            and oft_customer_queue_flow_template is not None
            and prompt_shortmusic_param is not None
            and lex_attribute_params is not None
        ):
            _enforce_flow_origin("OCFO-OFT-Unclaimed-Property-Customer-Queue")
            oft_cq_config = _build_config(
                flow_key="OCFO-OFT-Unclaimed-Property-Customer-Queue",
                flow_type="CUSTOMER_QUEUE",
                description="OFT Unclaimed Property customer queue flow",
                hours_key=None,
            )
            oft_cq_flow = flow_factory.build_flow(
                logical_id="OftCustomerQueueFlow",
                template=oft_customer_queue_flow_template,
                config=oft_cq_config,
                name=_flow_name("OCFO-OFT-Unclaimed-Property-Customer-Queue"),
            )
            oft_customer_queue_param = flow_factory.publish_parameter(
                logical_id="OftCustomerQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/flow/oft/customer-queue",
                value=oft_cq_flow.attr_contact_flow_arn,
            )
            oft_customer_queue_param_name = oft_customer_queue_param.parameter_name
            flow_context.oft_customer_queue_param = oft_customer_queue_param_name
            flow_context.add_mapping("a544fe98-c7a5-4db1-b8bb-7917f9ee50b1", oft_customer_queue_param_name)
            flow_context.add_mapping(
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/a544fe98-c7a5-4db1-b8bb-7917f9ee50b1",
                oft_customer_queue_param_name,
            )

        for flow_key, spec in dependency_flow_specs.items():
            template_entry = dependency_flow_templates.get(flow_key)
            if not template_entry:
                continue
            _enforce_flow_origin(flow_key)
            template_obj, flow_type, hours_override = template_entry
            safe_name = _safe_flow_key(flow_key)
            logical_suffix = safe_name.replace("-", "").replace("_", "") or "Flow"
            dep_config = _build_config(
                flow_key=flow_key,
                flow_type=flow_type,
                description=f"Imported contact flow {flow_key}",
                hours_key=hours_override or spec["hours_key"],
            )
            dep_flow = flow_factory.build_flow(
                logical_id=f"Prebuilt{logical_suffix}",
                template=template_obj,
                config=dep_config,
                name=_flow_name(flow_key),
            )
            param = flow_factory.publish_parameter(
                logical_id=f"Prebuilt{logical_suffix}Param",
                parameter_name=f"/connect/{project}/{environment_name}/flow/{safe_name.lower()}",
                value=dep_flow.attr_contact_flow_arn,
            )
            token_name = _flow_token_name(flow_key)
            for legacy_arn in spec["legacy_arns"]:
                flow_factory.register_token(legacy_arn, token_name, dep_flow.attr_contact_flow_arn)
                flow_context.add_mapping(legacy_arn, param.parameter_name)

        if features.include_ccu:
            _enforce_flow_origin("OCFO-CCU-MainFlow")
            ccu_attribute_config = AttributeRewriteConfig(
                customer_queue_param_name=ccu_customer_queue_param_name or inqueue_param,
            )
            ccu_flow_config = _build_config(
                flow_key="OCFO-CCU-MainFlow",
                flow_type="CONTACT_FLOW",
                description="OCFO CCU Main Flow",
                hours_key="ccu",
                attribute_config=ccu_attribute_config,
            )
            flow_factory.build_flow(
                logical_id="CcuMainFlow",
                template=ccu_flow_template,
                config=ccu_flow_config,
                name=_flow_name("OCFO-CCU-MainFlow"),
            )

        if features.include_oft:
            _enforce_flow_origin("OCFO-OFT-Unclaimed-Property-Flow")
            oft_attribute_config = AttributeRewriteConfig(
                customer_queue_param_name=oft_customer_queue_param_name or inqueue_param,
            )
            oft_flow_config = _build_config(
                flow_key="OCFO-OFT-Unclaimed-Property-Flow",
                flow_type="CONTACT_FLOW",
                description="OCFO OFT Unclaimed Property Flow",
                hours_key="oft",
                attribute_config=oft_attribute_config,
            )
            flow_factory.build_flow(
                logical_id="OftMainFlow",
                template=oft_flow_template,
                config=oft_flow_config,
                name=_flow_name("OCFO-OFT-Unclaimed-Property-Flow"),
            )

        sd_customer_queue_param_name: str | None = None
        sd_status_check_param_name: str | None = None
        if (
            features.include_service_desk
            and sd_main_flow_template
            and sd_status_check_flow_template
            and sd_customer_queue_flow_template
            and ocio_hours_id_param
            and prompt_shortmusic_param
            and vip_lambda_param
            and zendesk_lambda_param
            and lex_attribute_params
            and "MainMenuBot" in lex_attribute_params
            and "CallbackLexBot" in lex_attribute_params
        ):
            _enforce_flow_origin("OCFO-Service-Desk-Customer-Queue")
            sd_cq_config = _build_config(
                flow_key="OCFO-Service-Desk-Customer-Queue",
                flow_type="CUSTOMER_QUEUE",
                description="Service Desk customer queue flow",
                hours_key="sd_callback",
            )
            sd_customer_queue_flow = flow_factory.build_flow(
                logical_id="ServiceDeskCustomerQueueFlow",
                template=sd_customer_queue_flow_template,
                config=sd_cq_config,
                name=_flow_name("OCFO-Service-Desk-Customer-Queue"),
            )
            sd_customer_queue_param = flow_factory.publish_parameter(
                logical_id="SdCustomerQueueParam",
                parameter_name=f"/connect/{project}/{environment_name}/flow/sd/customer-queue",
                value=sd_customer_queue_flow.attr_contact_flow_arn,
            )
            sd_customer_queue_param_name = sd_customer_queue_param.parameter_name
            flow_context.add_mapping("5f9e2722-6f32-4d04-a99f-6120176803d8", sd_customer_queue_param_name)
            flow_context.add_mapping(
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/5f9e2722-6f32-4d04-a99f-6120176803d8",
                sd_customer_queue_param_name,
            )

            sd_attribute_config = AttributeRewriteConfig(
                service_desk_queue_param_name=sd_customer_queue_param_name,
            )

            status_post = (
                _sd_action_transform(
                    is_main_flow=False,
                    inqueue_param_name=inqueue_param,
                    sd_customer_queue_param_name=sd_customer_queue_param_name,
                    queue_params_map=queue_params,
                    module_params_map=module_params,
                    vip_lambda_param_name=vip_lambda_param,
                    zendesk_lambda_param_name=zendesk_lambda_param,
                    status_flow_param_name=None,
                ),
            )
            _enforce_flow_origin("OCFO-OCIO-SD-SelfService-StatusCheck")
            sd_status_config = _build_config(
                flow_key="OCFO-OCIO-SD-SelfService-StatusCheck",
                flow_type="CONTACT_FLOW",
                description="Service Desk Self Service Status Check",
                hours_key=None,
                attribute_config=sd_attribute_config,
                post_transforms=status_post,
            )
            sd_status_flow = flow_factory.build_flow(
                logical_id="ServiceDeskStatusCheckFlow",
                template=sd_status_check_flow_template,
                config=sd_status_config,
                name=_flow_name("OCFO-OCIO-SD-SelfService-StatusCheck"),
            )
            sd_status_param = flow_factory.publish_parameter(
                logical_id="SdStatusCheckFlowParam",
                parameter_name=f"/connect/{project}/{environment_name}/flow/sd/statuscheck",
                value=sd_status_flow.attr_contact_flow_arn,
            )
            sd_status_check_param_name = sd_status_param.parameter_name
            flow_context.add_mapping("507ff117-48cb-4617-8d82-f238dcb308c5", sd_status_check_param_name)
            flow_context.add_mapping(
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/507ff117-48cb-4617-8d82-f238dcb308c5",
                sd_status_check_param_name,
            )

            main_post = (
                _sd_action_transform(
                    is_main_flow=True,
                    inqueue_param_name=inqueue_param,
                    sd_customer_queue_param_name=sd_customer_queue_param_name,
                    queue_params_map=queue_params,
                    module_params_map=module_params,
                    vip_lambda_param_name=vip_lambda_param,
                    zendesk_lambda_param_name=zendesk_lambda_param,
                    status_flow_param_name=sd_status_check_param_name,
                ),
            )
            _enforce_flow_origin("OCFO-OCIO-Service-Desk-Flow")
            sd_main_config = _build_config(
                flow_key="OCFO-OCIO-Service-Desk-Flow",
                flow_type="CONTACT_FLOW",
                description="Service Desk Main Flow",
                hours_key=None,
                attribute_config=sd_attribute_config,
                post_transforms=main_post,
                hours_param_override=ocio_hours_id_param,
            )
            sd_main_flow = flow_factory.build_flow(
                logical_id="ServiceDeskMainFlow",
                template=sd_main_flow_template,
                config=sd_main_config,
                name=_flow_name("OCFO-OCIO-Service-Desk-Flow"),
            )
            flow_factory.publish_parameter(
                logical_id="SdMainFlowParam",
                parameter_name=f"/connect/{project}/{environment_name}/flow/sd/main",
                value=sd_main_flow.attr_contact_flow_arn,
            )

        if extra_flows:
            for flow_key, flow_tuple in extra_flows.items():
                _enforce_flow_origin(flow_key)
                template_obj, flow_type, hours_hint = _coerce_flow_spec(flow_tuple)
                safe_name = _safe_flow_key(flow_key)
                if not safe_name:
                    continue
                inferred_hours = hours_hint
                if not inferred_hours:
                    upper = flow_key.upper()
                    if "OFT" in upper:
                        inferred_hours = "oft"
                    elif "CCU" in upper or "DIFS" in upper:
                        inferred_hours = "ccu"
                extra_config = _build_config(
                    flow_key=flow_key,
                    flow_type=flow_type,
                    description=f"Imported contact flow {flow_key}",
                    hours_key=inferred_hours or "ccu",
                )
                logical_id = f"ExtraFlow{safe_name.replace('-', '').replace('_', '')}"
                extra_flow = flow_factory.build_flow(
                    logical_id=logical_id,
                    template=template_obj,
                    config=extra_config,
                    name=_flow_name(safe_name),
                )
                flow_factory.publish_parameter(
                    logical_id=f"{logical_id}Param",
                    parameter_name=f"/connect/{project}/{environment_name}/flow/{safe_name.lower()}",
                    value=extra_flow.attr_contact_flow_arn,
                )
