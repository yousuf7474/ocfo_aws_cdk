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

        # Lambda Functions - comprehensive ARN mappings for both old and new accounts
        # Lambda function categories:
        # - faq-content-retrieval: FAQ content from DynamoDB/S3
        # - vip-check-lambda: VIP status validation for routing
        # - connect-qic-dynamic-agent: Query Intent Classification
        # - zendesk-ticket-status-check-lambda: Zendesk ticket status queries
        # - zendesk-ticket-creation-lambda: Zendesk ticket creation
        # - ocfo-prompts-lambda: Dynamic greeting prompts
        # - callrecording-controls: Start/stop/pause/resume recording
        # - sendsms-lambda: SMS sending (DCSendSMS-MultipleInstances)
        # - ad-integration-api: Active Directory/Oomnitza integration
        # - phone-number-validation: Phone validation for callbacks
        # - phone-number-validation-sms: Phone validation for SMS
        
        # Account 648867426675 (us-west-2) - Legacy ARNs
        if lambda_params_by_name:
            # FAQ Content Retrieval Lambda
            arn_mapping["arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-faq-content-retrieval-function"] = lambda_params_by_name.get("faq-content-retrieval-function", lambda_arn_param or "")
            arn_mapping["arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-faq-content-retrieval-function"] = lambda_params_by_name.get("faq-content-retrieval-function", lambda_arn_param or "")
            # VIP Check Lambda
            arn_mapping["arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-vip-check-lambda"] = lambda_params_by_name.get("vip-check-lambda", vip_lambda_param or "")
            arn_mapping["arn:aws:lambda:us-west-2:648867426675:function:vip-check-lambda"] = lambda_params_by_name.get("vip-check-lambda", vip_lambda_param or "")
            # QIC Dynamic Agent Lambda
            arn_mapping["arn:aws:lambda:us-west-2:648867426675:function:connect-qic-dynamic-agent"] = lambda_params_by_name.get("connect-qic-dynamic-agent", lambda_arn_param or "")
            # Zendesk Status Check Lambda
            arn_mapping["arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-zendesk-ticket-status-check-lambda"] = lambda_params_by_name.get("zendesk-ticket-status-check-lambda", zendesk_lambda_param or "")
            arn_mapping["arn:aws:lambda:us-west-2:648867426675:function:zendesk-ticket-status-check-lambda"] = lambda_params_by_name.get("zendesk-ticket-status-check-lambda", zendesk_lambda_param or "")
            # Prompts Lambda
            arn_mapping["arn:aws:lambda:us-west-2:648867426675:function:ocfo-prompts-lambda"] = lambda_params_by_name.get("ocfo-prompts-lambda", lambda_arn_param or "")
            # AD Integration Lambda
            arn_mapping["arn:aws:lambda:us-west-2:648867426675:function:ad-integration-api"] = lambda_params_by_name.get("ad-integration-api", lambda_arn_param or "")
            
        # Account 538393771272 (us-east-1) - New environment ARNs
        if lambda_params_by_name:
            # Call Recording Controls Lambda
            arn_mapping["arn:aws:lambda:us-east-1:538393771272:function:dc-ocfo-callrecording-controls"] = lambda_params_by_name.get("callrecording-controls", lambda_arn_param or "")
            arn_mapping["arn:aws:lambda:us-east-1:538393771272:function:dc-ocfo-callrecording-controls-11251ce0-3064-45be-8c6a-0fffba249f4e"] = lambda_params_by_name.get("callrecording-controls", lambda_arn_param or "")
            # Zendesk Ticket Creation Lambda
            arn_mapping["arn:aws:lambda:us-east-1:538393771272:function:dc-ocfo-zendesk-ticket-creation-lambda-test"] = lambda_params_by_name.get("zendesk-ticket-creation-lambda", zendesk_lambda_param or "")
            arn_mapping["arn:aws:lambda:us-east-1:538393771272:function:dc-ocfo-zendesk-ticket-creation-lambda-test-c7b01b8a-9482-4c07-8c2b-65a9cef5ba04"] = lambda_params_by_name.get("zendesk-ticket-creation-lambda", zendesk_lambda_param or "")
            # SMS Lambda (DCSendSMS-MultipleInstances)
            arn_mapping["arn:aws:lambda:us-east-1:538393771272:function:DCSendSMS-MultipleInstances"] = lambda_params_by_name.get("sendsms-lambda", lambda_arn_param or "")
            arn_mapping["arn:aws:lambda:us-east-1:538393771272:function:DCSendSMS-MultipleInstances-6c619b37-b889-423e-b3ae-6b6f39a5b6f6"] = lambda_params_by_name.get("sendsms-lambda", lambda_arn_param or "")
            # Zendesk Status Check Lambda (new account)
            arn_mapping["arn:aws:lambda:us-east-1:538393771272:function:ocfo-dc-cdk-dev-zendesk-ticket-status-check-lambda"] = lambda_params_by_name.get("zendesk-ticket-status-check-lambda", zendesk_lambda_param or "")
            arn_mapping["arn:aws:lambda:us-east-1:538393771272:function:ocfo-dc-cdk-dev-dc-ocfo-dev-zendesk-ticket-status-check-lambda-43fba9ec-3c16-47d7-877c-31e462c0e1d9"] = lambda_params_by_name.get("zendesk-ticket-status-check-lambda", zendesk_lambda_param or "")
            # VIP Check Lambda (new account)
            arn_mapping["arn:aws:lambda:us-east-1:538393771272:function:sc-ocfo-dev-vip-check-lambda"] = lambda_params_by_name.get("vip-check-lambda", vip_lambda_param or "")
            arn_mapping["arn:aws:lambda:us-east-1:538393771272:function:sc-ocfo-dev-vip-check-lambda-90041535-35b8-4e94-a2eb-ce1ce44d0cda"] = lambda_params_by_name.get("vip-check-lambda", vip_lambda_param or "")
            # Phone Number Validation Lambdas
            arn_mapping["arn:aws:lambda:us-east-1:538393771272:function:ocfo-phone-number-validation"] = lambda_params_by_name.get("phone-number-validation", lambda_arn_param or "")
            arn_mapping["arn:aws:lambda:us-east-1:538393771272:function:ocfo-phone-number-validation-4e08a9e1-101c-4e65-8f45-2eaeb4674391"] = lambda_params_by_name.get("phone-number-validation", lambda_arn_param or "")
            arn_mapping["arn:aws:lambda:us-east-1:538393771272:function:ocfo-phone-number-validation-SMS"] = lambda_params_by_name.get("phone-number-validation-sms", lambda_arn_param or "")
            arn_mapping["arn:aws:lambda:us-east-1:538393771272:function:ocfo-phone-number-validation-SMS-8e823828-ec26-4727-afad-41e7db7fef28"] = lambda_params_by_name.get("phone-number-validation-sms", lambda_arn_param or "")

        # Lex V2 Bot Aliases - map all known Lex bot ARNs
        if lex_arn_params:
            for arn, param_name in lex_arn_params.items():
                if param_name:
                    arn_mapping[arn] = param_name
        
        # Legacy Lex bot alias ARNs from Account 538393771272 (us-east-1) 
        # These map to the dynamically created bots via lex_arn_params
        # Organized by domain: OFT (CCU + UProperty), OFOS (DIFS), OCIO (SD)
        legacy_lex_arn_map: Dict[str, str] = {
            # =================================================================
            # OFT Domain - CCU Lex Bots (oft-aws-* instance)
            # =================================================================
            "arn:aws:lex:us-east-1:538393771272:bot-alias/EBZUUG7QU1/8N1UUOB4MQ": "lex_oft_ccu_faq",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/JYDODLAIMJ/Q1AM5A1KWS": "lex_oft_ccu_reference_number",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/FZOUWZ3OBT/U1VM8TEYXX": "lex_oft_ccu_language",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/VMQL66LJ1Q/PO5L2BLSSQ": "lex_oft_ccu_menu",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/DHIAD2IQP0/4YBZLRKDGU": "lex_oft_ccu_callback",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/RKKYRBHO3C/LWKBOJDK1X": "lex_oft_ccu_survey",
            # =================================================================
            # OFT Domain - UProperty (Unclaimed Property) Lex Bots (oft-aws-* instance)
            # =================================================================
            "arn:aws:lex:us-east-1:538393771272:bot-alias/RUMDJHHY8E/S5IKG3JLK1": "lex_oft_uproperty_menu",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/XRAO5U6NY9/03KQXUAUX1": "lex_oft_uproperty_letters_submenu",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/PAOEZXTWEZ/DMVGXJNBVT": "lex_oft_uproperty_getletterid",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/JROQA5VMRU/BCS7O3RECV": "lex_oft_uproperty_callback",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/VX1UN8ZPSN/TYPWCBQODD": "lex_oft_uproperty_survey",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/U5YPWR3TV3/5WXUKMSYER": "lex_oft_uproperty_sms",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/MIEIQGSSFH/APKQAWRII1": "lex_oft_uproperty_sms_agent",
            # =================================================================
            # OFOS Domain - DIFS Lex Bots (ofos-aws-* instance)
            # =================================================================
            "arn:aws:lex:us-east-1:538393771272:bot-alias/IIFGFCQ42E/M7CEGZJCOL": "lex_ofos_difs_menu",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/DHJHLAJ1R5/WHPLOB607W": "lex_ofos_difs_faq",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/UYGWYHFRSO/W1OMOZSAOV": "lex_ofos_difs_callback",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/4WWAWIX4MI/0GATF3CLIY": "lex_ofos_difs_survey",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/FEFGEGT0HF/RBTITAQEK8": "lex_ofos_difs_sms",
            # =================================================================
            # OCIO Domain - Service Desk Lex Bots (ocio-aws-* instance)
            # =================================================================
            "arn:aws:lex:us-east-1:538393771272:bot-alias/IG5YKJBP1G/99BBIJ9ID6": "lex_ocio_sd_menu",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/UNT6CD7H9C/XJAE7F66ML": "lex_ocio_sd_faq",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/JHCTNEFWWF/RIRCLBM02T": "lex_ocio_sd_ticket_details",
            "arn:aws:lex:us-east-1:538393771272:bot-alias/YIBNJZMLQE/KAVLZXST67": "lex_ocio_sd_callback",
        }
        # Map legacy Lex ARNs to their corresponding SSM parameters
        if lex_arn_params:
            for legacy_arn, lex_key in legacy_lex_arn_map.items():
                # Direct lookup by lex_arn_params key
                if lex_key in lex_arn_params:
                    arn_mapping[legacy_arn] = lex_arn_params[lex_key]
                else:
                    # Fallback: check for partial match in param keys
                    for lex_param_key, lex_param_name in lex_arn_params.items():
                        if lex_key.lower() in lex_param_key.lower():
                            arn_mapping[legacy_arn] = lex_param_name
                            break

        # Hours of Operation - map by name patterns
        arn_mapping["OFT-Unclaimed Property"] = hours_params.get("oft", "")
        arn_mapping["OFT-UProperty"] = hours_params.get("oft", "")
        arn_mapping["OFT-UProperty-Callback"] = hours_params.get("oft_callback", "")
        arn_mapping["CCU-Central Collection Unit"] = hours_params.get("ccu", "")
        arn_mapping["OFT-CCU"] = hours_params.get("ccu", "")
        arn_mapping["OFT-CCU-Callback"] = hours_params.get("ccu_callback", "")
        arn_mapping["Service Desk"] = ocio_hours_id_param or ""
        arn_mapping["OCIO-SD"] = ocio_hours_id_param or ""
        arn_mapping["OCIO-SD-Callback"] = hours_params.get("sd_callback", "")
        arn_mapping["CCU-Central Collection Unit - CallBack"] = hours_params.get("ccu_callback", "")
        arn_mapping["Service Desk Callback Hours"] = hours_params.get("sd_callback", "")
        arn_mapping["Service Desk - Callback"] = hours_params.get("sd_callback", "")
        arn_mapping["OFOS-DIFS"] = hours_params.get("difs", "")
        arn_mapping["OFOS-DIFS-Callback"] = hours_params.get("difs_callback", "")
        # Map full ARN patterns for hours - Account 648867426675 (us-west-2) Legacy
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/4ffbeac6-f33c-4edb-9082-a05db3bc255b"] = hours_params.get("ccu", "")
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/5833173c-bb16-4143-a250-48464d89120c"] = hours_params.get("oft", "")
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/abb170c0-dde8-46bd-8349-1be9205752f8"] = ocio_hours_id_param or ""
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/1b824d7b-0a3a-4fca-9e5e-6ba2141ee81e"] = hours_params.get("oft_callback", "")
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/2e76f0c9-01ad-450f-a1b9-05b7668adb99"] = hours_params.get("ccu_callback", "")
        arn_mapping["arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/19b9141f-5038-46b9-8bd2-d2633a9413f7"] = hours_params.get("sd_callback", "")
        # Map full ARN patterns for hours - Account 538393771272 (us-east-1) New
        # OFT-CCU Hours
        arn_mapping["arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/operating-hours/aca4d26a-2c1d-49bb-be8b-354593a0498b"] = hours_params.get("ccu", "")
        arn_mapping["arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/operating-hours/ed6add91-5a78-457d-99c8-0f28412f77a4"] = hours_params.get("ccu", "")
        arn_mapping["arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/operating-hours/b5e1299d-1c9f-464d-ab39-9ca47e2b08df"] = hours_params.get("ccu_callback", "")
        # OFT-UProperty Hours
        arn_mapping["arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/operating-hours/a6c9b111-9df0-4316-83db-c13dec12fcf6"] = hours_params.get("oft", "")
        arn_mapping["arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/operating-hours/610b0d98-eb35-499c-9ff0-76531535dc4c"] = hours_params.get("oft_callback", "")
        # OFOS-DIFS Hours
        arn_mapping["arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/operating-hours/7e7f9441-437d-4c65-8ac8-86180fa5627f"] = hours_params.get("difs", "")
        arn_mapping["arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/operating-hours/d432132f-4e39-4205-b20f-529ee90a7105"] = hours_params.get("difs_callback", "")
        
        # Prompt ARN mappings - Account 538393771272 (us-east-1)
        if prompt_shortmusic_param:
            arn_mapping["arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/prompt/725bfe40-131e-48d8-ba72-b7776bce6bac"] = prompt_shortmusic_param
            arn_mapping["arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/prompt/b898333a-d06b-4e86-9557-6aeb70dd7e86"] = prompt_shortmusic_param
            # Prompt IDs (for partial matching)
            arn_mapping["725bfe40-131e-48d8-ba72-b7776bce6bac"] = prompt_shortmusic_param
            arn_mapping["b898333a-d06b-4e86-9557-6aeb70dd7e86"] = prompt_shortmusic_param
            arn_mapping["shortmusic60sec"] = prompt_shortmusic_param

        # Legacy queue ARN mappings - Account 648867426675 (us-west-2) and Account 538393771272 (us-east-1)
        legacy_queue_arn_map: Dict[str, list[str]] = {
            # OFT-UProperty Queues
            "OFT_UnclaimedProperty_CallbackQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/58ec3f5c-3296-42e9-9995-56d56429a301",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/fa7270af-e658-44ca-91ba-a3dd90a1e342",
            ],
            "OFT_UProperty_Callback": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/fa7270af-e658-44ca-91ba-a3dd90a1e342",
            ],
            "CarBootQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/85ce88c4-8ef7-4696-acd7-e2cef7fa08a3",
            ],
            "DMVQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/73487929-0309-4903-8948-9d994849d62b",
            ],
            "HarrisQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/8795ba1f-1df2-4379-a2fa-f3edf983aa31",
            ],
            "OtherQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/7b993cac-2ac1-47ed-a200-df268b515d7c",
            ],
            "SearchQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/ab35bee3-2e50-4120-ae1b-1b9d2c2e0eff",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/d7e37f81-5bd9-40be-8880-e980073db327",
            ],
            "OFT_UProperty_SearchProperty": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/d7e37f81-5bd9-40be-8880-e980073db327",
            ],
            "ClaimsPropertyQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/a2b18e0b-aa93-4f4f-84cd-584669928683",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/cb2f7550-9779-4022-92ec-36de6650992f",
            ],
            "OFT_UProperty_ClaimProperty": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/cb2f7550-9779-4022-92ec-36de6650992f",
            ],
            "HolderReportQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/c5cee1ed-9692-476e-8a3d-5053978c3822",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/dedf4a14-b826-4817-9af6-e6948d2d637b",
            ],
            "OFT_UProperty_HolderReporting": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/dedf4a14-b826-4817-9af6-e6948d2d637b",
            ],
            "AuditLetterQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/f115e198-eb8e-425e-9e25-e0f023679326",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/d1e1373b-c076-4b7e-bc4f-a268ae6e3cd7",
            ],
            "OFT_UProperty_AuditLetter": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/d1e1373b-c076-4b7e-bc4f-a268ae6e3cd7",
            ],
            "OtherLettersQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/9c0d2d86-f986-44e4-976b-b7fd0553f66a",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/f89452e9-e244-427c-848f-3775971cfae0",
            ],
            "OFT_UProperty_OtherLetters": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/f89452e9-e244-427c-848f-3775971cfae0",
            ],
            # OFT-CCU Queues
            "OFT_CCU_CallbackQueue": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/0f5d2727-a68f-4d86-be3d-5826821a15f3",
            ],
            "OFT_CCU_GeneralQueue": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/173f1e34-9323-4291-96ff-ad30e74a1e67",
            ],
            # OCIO-SD Queues (merged OCFO_ and OCIO_ prefixes - both reference same queues)
            "OCFO_SD_ApplicationRequest": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/f87f6aba-7775-409e-ac3c-3941d8cd458c",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/077a23ed-512d-48cc-8648-41363e3dc4b4",
            ],
            "OCFO_SD_EquipmentRequest": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/2c8bb91b-3345-4586-b3a9-7051eb44d24d",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/07c83ac6-9c9b-4d21-889f-8e0e1e55e9d3",
            ],
            "OCFO_SD_OtherRequests": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/81a3fd0b-a932-4ea9-909e-e5105052e115",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/0f024c92-9349-4d49-9b7b-7b6614aea0fa",
                # SD general fallback queue (for "didn't understand, transfer to agent" scenarios)
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/f89452e9-e244-427c-848f-3775971cfae0",
            ],
            "OCFO_SD_VIPQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/fcef8b6a-2b56-440a-af39-e6e24aec0bee",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/17cab1fa-c1f6-488c-b9d4-34cffc78d19f",
            ],
            "OCFO_SD_VPNQuery": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/0b04380b-1e3b-4861-b509-6b1b4bc2997f",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/1e848fae-2d3c-4eec-8881-3e67264c6bef",
            ],
            "OCFO_SD_StatusCheck": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/9336cd06-e052-4dbc-a205-f7ca3f49a0e9",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/2130f699-0346-4293-b492-4f177aebb30d",
            ],
            "ServiceDeskDefaultQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/bc271416-8a09-478f-8b07-11b729cacb50",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/428dc808-38c3-4a4b-ab37-852f466563ff",
            ],
            "BasicQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/1f3b66e0-dcb3-4240-81b8-21a3d67cf0e3",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/438aa81b-2672-4f2d-8547-55e271124d61",
            ],
            # OFOS-DIFS Queues
            "DIFSGeneralQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/2835ed56-9737-4b1d-bd73-4474d2f4fef5",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/61f8afd7-dcc9-463f-a39e-b266ccb42e9c",
            ],
            "OFOS_DIFS_General_Inquiry": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/61f8afd7-dcc9-463f-a39e-b266ccb42e9c",
            ],
            "DIFS_CallbackQueue": [
                "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/6907384a-570f-4e80-a578-60245196d5c3",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/6f7b76a4-942e-481f-8f84-b376317d64c4",
            ],
            "OFOS_DIFS_Callback": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/6f7b76a4-942e-481f-8f84-b376317d64c4",
            ],
            # Additional queues from 538393771272 that need mapping
            # OFT-UProperty callback queue (maps to OFT_UnclaimedProperty_CallbackQueue)
            "OFT_UProperty_Callback": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/fa7270af-e658-44ca-91ba-a3dd90a1e342",
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/c4133917-ce35-402c-8097-89114737cac0",
            ],
            # OFT-UProperty queues
            "OFT_UProperty_SearchProperty": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/d7e37f81-5bd9-40be-8880-e980073db327",
            ],
            "OFT_UProperty_ClaimProperty": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/cb2f7550-9779-4022-92ec-36de6650992f",
            ],
            "OFT_UProperty_HolderReporting": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/dedf4a14-b826-4817-9af6-e6948d2d637b",
            ],
            "OFT_UProperty_AuditLetter": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/d1e1373b-c076-4b7e-bc4f-a268ae6e3cd7",
            ],
            "OFT_UProperty_OtherLetters": [
                "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/f89452e9-e244-427c-848f-3775971cfae0",
            ],
        }
        # Also create mappings from OFT_UProperty_ names to OFT_ queue params
        oft_queue_aliases = {
            "OFT_UProperty_Callback": "OFT_UnclaimedProperty_CallbackQueue",
            "OFT_UProperty_SearchProperty": "SearchQueue",
            "OFT_UProperty_ClaimProperty": "ClaimsPropertyQueue",
            "OFT_UProperty_HolderReporting": "HolderReportQueue",
            "OFT_UProperty_AuditLetter": "AuditLetterQueue",
            "OFT_UProperty_OtherLetters": "OtherLettersQueue",
        }
        for alias_name, canonical_name in oft_queue_aliases.items():
            param_name = queue_params.get(canonical_name)
            if param_name:
                legacy_arns = legacy_queue_arn_map.get(alias_name, [])
                for legacy_arn in legacy_arns:
                    arn_mapping[legacy_arn] = param_name
                    arn_mapping[legacy_arn.split("/")[-1]] = param_name
        for queue_name, param_name in queue_params.items():
            if not param_name:
                continue
            legacy_arns = legacy_queue_arn_map.get(queue_name, [])
            for legacy_arn in legacy_arns:
                arn_mapping[legacy_arn] = param_name
                arn_mapping[legacy_arn.split("/")[-1]] = param_name
            # Handle OCFO_/OCIO_ prefix variations for SD queues
            if queue_name.startswith("OCFO_SD_"):
                ocio_variant = queue_name.replace("OCFO_SD_", "OCIO_SD_")
                ocio_legacy_arns = legacy_queue_arn_map.get(ocio_variant, [])
                for legacy_arn in ocio_legacy_arns:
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
            # Fallback "didn't understand, transfer to agent" queue
            "08b9a00b-f937-49bf-822c-28693f602c9e": "$.Attributes.OCFO_SD_OtherRequests",
        }
        # Queue ARNs from old account (538393771272) that should be replaced with OCFO_SD_StatusCheck in SD flows
        SD_STATUS_QUEUE_ARNS = {
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/dedf4a14-b826-4817-9af6-e6948d2d637b",
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/queue/2130f699-0346-4293-b492-4f177aebb30d",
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
                
                # For StatusCheck flow, inject required attributes into "Flow Variables" action
                if not is_main_flow and sd_customer_queue_param_name:
                    for action in actions:
                        if not isinstance(action, dict):
                            continue
                        if action.get("Identifier") == "Flow Variables" and action.get("Type") == "UpdateContactAttributes":
                            params = action.get("Parameters", {})
                            attrs = params.get("Attributes", {})
                            if isinstance(attrs, dict):
                                # Add customer queue flow reference using SSM dynamic reference
                                attrs["OCFOSDCustomerQueue"] = as_ssm_ref(sd_customer_queue_param_name)
                            break
                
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
                        # Handle both "Status Check Queue" and "Status-Check-Queue" identifiers
                        elif identifier in ("Status Check Queue", "Status-Check-Queue"):
                            target_param = queue_params_map.get("OCFO_SD_StatusCheck")
                            if target_param:
                                params["QueueId"] = as_ssm_ref(target_param)
                        # Replace specific queue ARNs from old account that should be StatusCheck
                        elif queue_id in SD_STATUS_QUEUE_ARNS:
                            target_param = queue_params_map.get("OCFO_SD_StatusCheck")
                            if target_param:
                                params["QueueId"] = as_ssm_ref(target_param)
                    # Note: Amazon Connect doesn't support SSM dynamic references in EventHooks
                    # For UpdateContactEventHooks actions, EventHooks is REQUIRED
                    # Replace hardcoded ARNs with contact attribute references
                    event_hooks = params.get("EventHooks")
                    action_type = action.get("Type", "")
                    if isinstance(event_hooks, dict):
                        for hook_key, hook_val in list(event_hooks.items()):
                            needs_replacement = False
                            if isinstance(hook_val, str) and "538393771272" in hook_val:
                                needs_replacement = True
                            elif isinstance(hook_val, dict):
                                if "id" in hook_val and "538393771272" in str(hook_val.get("id", "")):
                                    needs_replacement = True
                                elif "displayName" in hook_val:
                                    needs_replacement = True
                            
                            if needs_replacement:
                                # Map EventHook types to their attribute references
                                attr_map = {
                                    "CustomerQueue": "$.Attributes.OCFOSDCustomerQueue",
                                    "AgentWhisper": "$.Attributes.OCFOAgentWhisperFlow",
                                    "CustomerRemaining": "$.Attributes.OCFOSurveyFlow",
                                    "DefaultAgentUI": "$.Attributes.SD_TicketDetails_Popup_Flow",
                                }
                                if hook_key in attr_map:
                                    event_hooks[hook_key] = attr_map[hook_key]
                                elif action_type != "UpdateContactEventHooks":
                                    # Only delete EventHooks from non-UpdateContactEventHooks actions
                                    del event_hooks[hook_key]
                        
                        # If EventHooks is now empty and action is NOT UpdateContactEventHooks, remove it
                        if not event_hooks and action_type != "UpdateContactEventHooks":
                            del params["EventHooks"]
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
                    "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/b51f956e-d914-443b-85c3-08bb9d66363a",
                    # Account 538393771272 (us-east-1)
                    "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/035a521b-c93a-4efb-b9eb-8f191f24c211",
                ],
            },
            "OCFO-CCU-ReferenceNumber-Popup-Flow": {
                "flow_type": "CONTACT_FLOW",
                "hours_key": "ccu",
                "legacy_arns": [
                    "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/64b7fe6e-1209-4363-ac3b-1d346201e096",
                    # Account 538393771272 (us-east-1)
                    "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/578cbb07-b08d-4064-9b1a-073b2c3b69d1",
                ],
            },
            "OFT-CCU-ReferenceNumber-Popup-Flow": {
                "flow_type": "CONTACT_FLOW",
                "hours_key": "ccu",
                "legacy_arns": [
                    "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/578cbb07-b08d-4064-9b1a-073b2c3b69d1",
                ],
            },
            "OCFO-OFT-Unclaimed-Property-Letter-ID-Popup-Flow": {
                "flow_type": "CONTACT_FLOW",
                "hours_key": "oft",
                "legacy_arns": [
                    "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/283f582d-f830-4258-a2da-ca9607e6ff0f",
                    # Account 538393771272 (us-east-1)
                    "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/74d0c021-adff-49d1-bea7-78f55738320b",
                ],
            },
            "OFT-UProperty-Letter-ID-Popup-Flow": {
                "flow_type": "CONTACT_FLOW",
                "hours_key": "oft",
                "legacy_arns": [
                    "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/74d0c021-adff-49d1-bea7-78f55738320b",
                ],
            },
            "OCFO-DIFS-Customer-Queue": {
                "flow_type": "CUSTOMER_QUEUE",
                "hours_key": "ccu",
                "legacy_arns": [
                    "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/b4972278-d905-47f8-89be-2f55e4faa029",
                    # Account 538393771272 (us-east-1)
                    "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/1746468f-71ab-4114-bc52-42853c0c48a5",
                ],
            },
            # Additional flows from 538393771272
            "OFOS-DIFS-Customer-Queue-Flow": {
                "flow_type": "CUSTOMER_QUEUE",
                "hours_key": "difs",
                "legacy_arns": [
                    "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/1746468f-71ab-4114-bc52-42853c0c48a5",
                ],
            },
            "OFT-CCU-MainFlow": {
                "flow_type": "CONTACT_FLOW",
                "hours_key": "ccu",
                "legacy_arns": [
                    "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/53f2287e-1d91-41eb-8716-b80ba68428a9",
                ],
            },
            "OFT-CCU-Customer-Queue": {
                "flow_type": "CUSTOMER_QUEUE",
                "hours_key": "ccu",
                "legacy_arns": [
                    "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/6ac65a33-6c89-4e3f-a0bc-ac2445a2063f",
                ],
            },
            "OFT-CCU-Survey-Flow": {
                "flow_type": "CONTACT_FLOW",
                "hours_key": "ccu",
                "legacy_arns": [
                    "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/8d4ced2d-81b0-487b-8024-e1838c3ec9a5",
                ],
            },
            "OFT-UProperty-Main-Flow": {
                "flow_type": "CONTACT_FLOW",
                "hours_key": "oft",
                "legacy_arns": [
                    "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/bd4148ff-ac28-433a-a981-f6373fcaf295",
                ],
            },
            "OFT-UProperty-Customer-Queue-Flow": {
                "flow_type": "CUSTOMER_QUEUE",
                "hours_key": "oft",
                "legacy_arns": [
                    "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/c3861dad-ff02-49ab-af78-2c4a9abd08bd",
                ],
            },
            "OFT-UProperty-Survey-Flow": {
                "flow_type": "CONTACT_FLOW",
                "hours_key": "oft",
                "legacy_arns": [
                    "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/c8e42cc7-62c2-4f21-86fd-56fc310a6aaa",
                ],
            },
            "OCIO-SD-TicketDetails-Popup-Flow": {
                "flow_type": "CONTACT_FLOW",
                "hours_key": "sd",
                "legacy_arns": [
                    "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/eb618594-413d-4cbe-af59-9feeeca7afe1",
                ],
            },
        }
        
        # Add flow module ARN mappings from Account 538393771272 (us-east-1)
        # These map legacy module ARNs to new SSM parameters via module_params
        legacy_module_arn_map: Dict[str, str] = {
            # OFT-CCU Modules
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/flow-module/02466981-7d36-4d5e-906e-2db846982689": "OFT-CCU-BroadcastModule",
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/flow-module/1a4e281b-6fee-4b3d-9af4-ae58190bbf7a": "OFT-CCU-Emergency-Weather-Module",
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/flow-module/27ede882-d8b5-44c5-9586-6d75b9f83864": "OFT-CCU-SMS-Module",
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/flow-module/2b3ef9c4-8f60-4fbf-b7a1-8ab98bf60bbf": "OFT-CCU-ReferenceNumberModule",
            # OFT-UProperty Modules
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/flow-module/2d9c0cef-05b0-4813-a890-6cf17c989b21": "OFT-UProperty-Broadcast-Module",
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/flow-module/4a60bfed-0826-462e-b204-0518ddf43cdc": "OFT-UProperty-Emergency-Weather-Module",
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/flow-module/70de1881-0ee8-4a74-8d10-75441246c1c2": "OFT-UProperty-SMS-Module",
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/flow-module/87d3a207-cba4-4a39-8df3-4b729b041aa5": "OFT-UProperty-GetLetterID-Module",
            # OFOS-DIFS Modules
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/flow-module/afefa77e-f3d4-4705-af00-172097008cd5": "OFOS-DIFS-Broadcast-Module",
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/flow-module/bab6e858-61d9-4e46-96d0-b882d179064a": "OFOS-DIFS-Emergency-Weather-Module",
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/flow-module/d1900fd2-2216-4af6-b3ef-a0b525da86c6": "OFOS-DIFS-SMS-Module",
            # OCIO-SD Modules
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/flow-module/d93c05eb-50aa-4892-a991-ce493299abcd": "OCIO-SD-BroadcastModule",
            "arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/flow-module/f28f12c8-5e55-497e-b781-2cbe6f660d89": "OCIO-SD-Emergency-Weather-Module",
        }
        # Map legacy module ARNs to SSM parameters
        for legacy_arn, module_name in legacy_module_arn_map.items():
            # Map based on module type patterns
            module_name_lower = module_name.lower()
            if "broadcast" in module_name_lower:
                module_param = module_params.get("broadcast", "")
            elif "emergency" in module_name_lower or "weather" in module_name_lower:
                module_param = module_params.get("emergency", "")
            elif "sms" in module_name_lower:
                module_param = module_params.get("sms", "")
            elif "reference" in module_name_lower:
                module_param = module_params.get("reference_number", "")
            elif "letter" in module_name_lower or "getletterid" in module_name_lower:
                module_param = module_params.get("get_letter_id", "")
            elif "zendesk" in module_name_lower:
                module_param = module_params.get("zendesk", "")
            else:
                module_param = ""
            if module_param:
                arn_mapping[legacy_arn] = module_param
                # Also map the module ID (last part of ARN)
                module_id = legacy_arn.split("/")[-1]
                arn_mapping[module_id] = module_param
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
