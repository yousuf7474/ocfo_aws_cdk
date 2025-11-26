from aws_cdk import (
    Stack,
    aws_iam as iam,
    aws_lex as lex,
    aws_ssm as ssm,
    aws_connect as connect,
    aws_s3 as s3,
    aws_s3_assets as s3_assets,
    aws_s3_deployment as s3deploy,
    aws_appintegrations as appintegrations,
    aws_kms as kms,
    custom_resources as cr,
)
import aws_cdk as cdk
import json
import os
import re
from typing import Any, Dict, Iterable
def _sanitize_lex_name(value: str, *, fallback: str = "lex-resource", max_length: int = 50) -> str:
    """
    Amazon Lex bot and alias names only allow letters, numbers, hyphens, and underscores.
    Normalize any user/project derived strings so deployments are stable per project.
    """
    sanitized = re.sub(r"[^A-Za-z0-9-]", "-", value or "")
    sanitized = re.sub(r"-{2,}", "-", sanitized).strip("-")
    if not sanitized:
        sanitized = fallback
    if len(sanitized) > max_length:
        sanitized = sanitized[:max_length]
    return sanitized


def _sanitize_hyphen_name(
    value: str,
    *,
    fallback: str = "resource",
    max_length: int = 63,
    lowercase: bool = False,
) -> str:
    sanitized = re.sub(r"[^A-Za-z0-9-]", "-", value or "")
    sanitized = re.sub(r"-{2,}", "-", sanitized).strip("-")
    if not sanitized:
        sanitized = fallback
    if lowercase:
        sanitized = sanitized.lower()
    if len(sanitized) > max_length:
        sanitized = sanitized[:max_length]
    return sanitized


def _normalize_connect_instance_id(raw_value: str) -> str:
    """
    Accept either a bare Amazon Connect instance ID or a full ARN and always return the ID.
    Some legacy SSM parameters were populated with the ARN, which causes property validation
    errors for resources that expect only the GUID.
    """
    value = (raw_value or "").strip()
    if value.startswith("arn:aws:connect:"):
        # ARN format: arn:aws:connect:region:account:instance/<instanceId>
        parts = value.split("/", 1)
        if len(parts) == 2 and parts[1]:
            return parts[1]
    return value

try:
    from ..config.lex_specs import LEX_BOT_SPECS, LexAliasSpec, LexBotSpec
except ImportError:
    try:
        from infra.config.lex_specs import LEX_BOT_SPECS, LexAliasSpec, LexBotSpec  # type: ignore
    except ImportError:
        from config.lex_specs import LEX_BOT_SPECS, LexAliasSpec, LexBotSpec  # type: ignore


def _discover_lex_locales(bot_root: str) -> tuple[str, ...]:
    locales_dir = os.path.join(bot_root, "BotLocales")
    locales: list[str] = []
    if os.path.isdir(locales_dir):
        for locale_id in os.listdir(locales_dir):
            locale_path = os.path.join(locales_dir, locale_id, "BotLocale.json")
            if not os.path.isfile(locale_path):
                continue
            try:
                with open(locale_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                locales.append(data.get("identifier", locale_id))
            except Exception:
                locales.append(locale_id)
    return tuple(locales) if locales else ("en_US",)


def _discover_lex_exports(base_dir: str) -> Dict[str, Dict[str, Any]]:
    exports: Dict[str, Dict[str, Any]] = {}
    if not os.path.isdir(base_dir):
        return exports
    for entry in os.listdir(base_dir):
        folder = os.path.join(base_dir, entry)
        if not os.path.isdir(folder):
            continue
        bot_root = None
        for child in os.listdir(folder):
            candidate = os.path.join(folder, child)
            if os.path.isdir(candidate) and os.path.isfile(os.path.join(candidate, "Bot.json")):
                bot_root = candidate
                break
        if bot_root is None:
            continue
        try:
            with open(os.path.join(bot_root, "Bot.json"), "r", encoding="utf-8") as f:
                bot_doc = json.load(f)
        except Exception:
            continue
        identifier = bot_doc.get("identifier")
        if not identifier:
            continue
        exports[identifier] = {
            "path": folder,
            "idle_session_ttl": bot_doc.get("idleSessionTTLInSeconds", 300),
            "locales": _discover_lex_locales(bot_root),
        }
    return exports


class ExternalRefsStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn_ssm_param: str,
        connect_instance_id_ssm_param: str | None = None,
        survey_template: Dict[str, Any] | None = None,
        use_kms: bool = True,
        s3_kms_key_arn: str = "",
        default_kms_key_arn: str = "",
        enable_wisdom_data_integration: bool = False,
        wisdom_data_source_uri: str = "",
        lex_alias_whitelist: Iterable[str] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Look up Connect Instance ARN (for prompt and contact flow)
        instance_arn = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "InstanceArnParam",
            parameter_name=connect_instance_arn_ssm_param,
            simple_name=False,
        ).string_value
        instance_id_param = connect_instance_id_ssm_param
        if not instance_id_param:
            trimmed = connect_instance_arn_ssm_param.rstrip("/")
            instance_id_param = trimmed[:-3] + "id" if trimmed.endswith("arn") else f"{trimmed}/id"
        instance_id_raw = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "InstanceIdParam",
            parameter_name=instance_id_param,
            simple_name=False,
        ).string_value
        instance_id = _normalize_connect_instance_id(instance_id_raw)

        project_env_prefix = _sanitize_hyphen_name(f"{project}-{environment_name}", fallback="connect-scope")
        project_env_prefix_lower = _sanitize_hyphen_name(
            f"{project}-{environment_name}", fallback="connect-scope", lowercase=True
        )

        # Ensure Lex V2 service-linked role exists (safe no-op if already present).
        lex_slr = cr.AwsCustomResource(
            self,
            "EnsureLexV2ServiceLinkedRole",
            on_create=cr.AwsSdkCall(
                service="IAM",
                action="createServiceLinkedRole",
                parameters={
                    "AWSServiceName": "lexv2.amazonaws.com",
                    "Description": "Service-linked role required for Amazon Lex V2 bots managed by Connect pipelines",
                },
                physical_resource_id=cr.PhysicalResourceId.of("EnsureLexV2ServiceLinkedRole"),
                ignore_error_codes_matching="AccessDenied|InvalidInput|EntityAlreadyExists",
            ),
            on_update=cr.AwsSdkCall(
                service="IAM",
                action="createServiceLinkedRole",
                parameters={"AWSServiceName": "lexv2.amazonaws.com"},
                physical_resource_id=cr.PhysicalResourceId.of("EnsureLexV2ServiceLinkedRole"),
                ignore_error_codes_matching="AccessDenied|InvalidInput|EntityAlreadyExists",
            ),
            policy=cr.AwsCustomResourcePolicy.from_statements(
                [
                    iam.PolicyStatement(
                        actions=[
                            "iam:CreateServiceLinkedRole",
                            "iam:GetRole",
                            "iam:ListRoles",
                        ],
                        resources=["*"],
                    )
                ]
            ),
            install_latest_aws_sdk=False,
        )
        service_linked_role_arn = f"arn:aws:iam::{self.account}:role/aws-service-role/lexv2.amazonaws.com/AWSServiceRoleForLexV2Bots"

        lex_exports = _discover_lex_exports(os.path.join(os.path.dirname(__file__), "..", "..", "lex_bots"))

        self.lex_alias_params: Dict[str, ssm.StringParameter] = {}
        self.lex_alias_resources: Dict[str, lex.CfnBotAlias] = {}

        def _fallback_locale(locale_id: str) -> lex.CfnBot.BotLocaleProperty:
            description = "English (US)" if locale_id == "en_US" else ("Spanish (US)" if locale_id == "es_US" else locale_id)
            return lex.CfnBot.BotLocaleProperty(
                locale_id=locale_id,
                nlu_confidence_threshold=0.4,
                description=description,
                slot_types=[],
                intents=[
                    lex.CfnBot.IntentProperty(
                        name="FallbackIntent",
                        parent_intent_signature="AMAZON.FallbackIntent",
                    ),
                    lex.CfnBot.IntentProperty(
                        name="DefaultMenuIntent",
                        sample_utterances=[
                            lex.CfnBot.SampleUtteranceProperty(utterance="help"),
                            lex.CfnBot.SampleUtteranceProperty(utterance="menu"),
                            lex.CfnBot.SampleUtteranceProperty(utterance="operator"),
                        ],
                    ),
                ],
            )

        def _set_child_directed_false(bot: lex.CfnBot) -> None:
            """
            CloudFormation expects the DataPrivacy property to use `ChildDirected`
            (PascalCase). The Lex L1 construct emits `childDirected`, which causes
            AWS::EarlyValidation::PropertyValidation to fail. Normalize the casing
            for every bot we create, regardless of whether it originates from an
            imported Lex export or from the fallback definition.
            """
            bot.add_deletion_override("Properties.DataPrivacy.childDirected")
            bot.add_override("Properties.DataPrivacy.ChildDirected", False)

        def _create_bot_from_spec(bot_spec: LexBotSpec) -> tuple[lex.CfnBot, lex.CfnBotVersion, tuple[str, ...]]:
            export_meta = lex_exports.get(bot_spec.bot_id) if bot_spec.bot_id else None

            raw_bot_name = f"{project}-{environment_name}-{bot_spec.bot_name_suffix}"
            bot_name = _sanitize_lex_name(raw_bot_name, fallback=bot_spec.bot_name_suffix or "lex-bot")
            locales = export_meta["locales"] if export_meta and export_meta.get("locales") else bot_spec.locales

            common_kwargs = dict(
                role_arn=service_linked_role_arn,
                data_privacy=lex.CfnBot.DataPrivacyProperty(child_directed=False),
                idle_session_ttl_in_seconds=export_meta.get("idle_session_ttl", bot_spec.idle_session_ttl)
                if export_meta
                else bot_spec.idle_session_ttl,
                auto_build_bot_locales=False,
            )

            if export_meta:
                asset = s3_assets.Asset(
                    self,
                    f"{bot_spec.logical_name}LexAsset",
                    path=export_meta["path"],
                )
                s3_location_kwargs: Dict[str, Any] = {
                    "s3_bucket": asset.s3_bucket_name,
                    "s3_object_key": asset.s3_object_key,
                }
                asset_version = getattr(asset, "s3_object_version", None)
                if asset_version:
                    s3_location_kwargs["s3_object_version"] = asset_version

                bot = lex.CfnBot(
                    self,
                    f"{bot_spec.logical_name}Bot",
                    name=bot_name,
                    bot_file_s3_location=lex.CfnBot.S3LocationProperty(**s3_location_kwargs),
                    **common_kwargs,
                )
                asset.grant_read(iam.ServicePrincipal("lexv2.amazonaws.com"))
            else:
                bot = lex.CfnBot(
                    self,
                    f"{bot_spec.logical_name}Bot",
                    name=bot_name,
                    bot_locales=[_fallback_locale(locale_id) for locale_id in locales],
                    **common_kwargs,
                )

            _set_child_directed_false(bot)

            bot_version = lex.CfnBotVersion(
                self,
                f"{bot_spec.logical_name}BotVersion",
                bot_id=bot.attr_id,
                bot_version_locale_specification=[
                    lex.CfnBotVersion.BotVersionLocaleSpecificationProperty(
                        locale_id=locale_id,
                        bot_version_locale_details=lex.CfnBotVersion.BotVersionLocaleDetailsProperty(
                            source_bot_version="DRAFT",
                        ),
                    )
                    for locale_id in locales
                ],
            )
            bot_version.node.add_dependency(bot)
            return bot, bot_version, locales

        def _create_alias(
            bot_spec: LexBotSpec,
            alias_spec: LexAliasSpec,
            bot: lex.CfnBot,
            bot_version: lex.CfnBotVersion,
            locales: tuple[str, ...],
        ) -> tuple[ssm.StringParameter, lex.CfnBotAlias]:
            alias = lex.CfnBotAlias(
                self,
                f"{bot_spec.logical_name}{alias_spec.alias_name.replace('-', '').title()}Alias",
                bot_alias_name=f"{alias_spec.alias_name}-{environment_name}",
                bot_id=bot.attr_id,
                bot_version=bot_version.attr_bot_version,
                bot_alias_locale_settings=[
                    lex.CfnBotAlias.BotAliasLocaleSettingsItemProperty(
                        locale_id=locale_id,
                        bot_alias_locale_setting=lex.CfnBotAlias.BotAliasLocaleSettingsProperty(enabled=True),
                    )
                    for locale_id in locales
                ],
            )
            alias.node.add_dependency(bot_version)
            param_name = alias_spec.param_suffix.lstrip("/")
            alias_arn = cdk.Stack.of(self).format_arn(
                service="lex",
                resource="bot-alias",
                resource_name=f"{bot.attr_id}/{alias.attr_bot_alias_id}",
            )
            parameter = ssm.StringParameter(
                self,
                f"{bot_spec.logical_name}{alias_spec.key.replace('_', '').title()}Param",
                parameter_name=f"/connect/{project}/{environment_name}/{param_name}",
                string_value=alias_arn,
            )
            parameter.node.add_dependency(alias)
            return parameter, alias

        allowed_alias_keys = None if lex_alias_whitelist is None else set(lex_alias_whitelist)

        for bot_spec in LEX_BOT_SPECS:
            alias_specs = (
                bot_spec.alias_specs
                if allowed_alias_keys is None
                else tuple(alias for alias in bot_spec.alias_specs if alias.key in allowed_alias_keys)
            )
            if not alias_specs:
                continue
            bot, bot_version, locales = _create_bot_from_spec(bot_spec)
            for alias_spec in alias_specs:
                param, alias_resource = _create_alias(bot_spec, alias_spec, bot, bot_version, locales)
                self.lex_alias_params[alias_spec.key] = param
                self.lex_alias_resources[alias_spec.key] = alias_resource

        # Provide alternative keys for compatibility
        if "lex_sd_main_menu" in self.lex_alias_params and "lex_sd_vip_alias" not in self.lex_alias_params:
            self.lex_alias_params["lex_sd_vip_alias"] = self.lex_alias_params["lex_sd_main_menu"]
            if "lex_sd_main_menu" in self.lex_alias_resources:
                self.lex_alias_resources["lex_sd_vip_alias"] = self.lex_alias_resources["lex_sd_main_menu"]

        def _require_alias(key: str) -> ssm.StringParameter:
            if key not in self.lex_alias_params:
                raise ValueError(f"Lex alias '{key}' was not created")
            return self.lex_alias_params[key]

        self.lex_oft_menu_alias_param = self.lex_alias_params.get("lex_oft_menu_alias")
        self.lex_ccu_faq_alias_param = self.lex_alias_params.get("lex_ccu_faq_alias")
        self.lex_ccu_main_menu_param = self.lex_alias_params.get("lex_ccu_main_menu")
        self.lex_ccu_main_menu_es_param = self.lex_alias_params.get("lex_ccu_main_menu_es")
        self.lex_sd_main_menu_param = self.lex_alias_params.get("lex_sd_main_menu")

        # Automatically associate every Lex bot alias with the Amazon Connect instance
        # so the bots appear under Amazon Lex integrations (enables bot management
        # and analytics toggles without manual console steps).
        seen_alias_nodes: set[str] = set()
        for alias_key, alias_resource in self.lex_alias_resources.items():
            node_path = alias_resource.node.path
            if node_path in seen_alias_nodes:
                continue
            seen_alias_nodes.add(node_path)
            association = connect.CfnIntegrationAssociation(
                self,
                f"{alias_resource.node.id}Association",
                instance_id=instance_id,
                integration_arn=alias_resource.attr_arn,
                integration_type="LEX_BOT",
            )
            association.node.add_dependency(alias_resource)

        # Amazon Q in Connect domain (using Wisdom KnowledgeBase) with S3 integration
        # Use CFN L1 for Wisdom resources and AppIntegrations
        try:
            from aws_cdk import aws_wisdom as wisdom
        except Exception as e:
            raise RuntimeError(
                "aws_cdk.aws_wisdom is not available. Please upgrade aws-cdk-lib to a version that includes Wisdom (Amazon Q in Connect) CFN resources."
            )

        wisdom_assistant_param = None
        if wisdom is not None:
            account_component = self.account if self.account else cdk.Aws.ACCOUNT_ID
            faqs_bucket_name = cdk.Fn.join(
                "-",
                [
                    project_env_prefix_lower,
                    cdk.Token.as_string(account_component),
                    "faqs",
                ],
            )
            # S3 bucket for FAQs content
            # Bucket name uses project-environment prefix (S3 bucket names are globally unique)
            faqs_key_prefix = "faqs"
            if use_kms:
                faqs_bucket = s3.Bucket(
                    self,
                    "FaqsBucket",
                    bucket_name=faqs_bucket_name,
                    block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
                    encryption=s3.BucketEncryption.KMS,
                    encryption_key=kms.Key.from_key_arn(self, "FaqsBucketKmsKey", s3_kms_key_arn),
                    enforce_ssl=True,
                    versioned=True,
                    removal_policy=cdk.RemovalPolicy.RETAIN,
                )
            else:
                # Use AWS-managed KMS for S3 so AppIntegrations can reference alias/aws/s3
                faqs_bucket = s3.Bucket(
                    self,
                    "FaqsBucket",
                    bucket_name=faqs_bucket_name,
                    block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
                    encryption=s3.BucketEncryption.KMS_MANAGED,
                    enforce_ssl=True,
                    versioned=True,
                    removal_policy=cdk.RemovalPolicy.RETAIN,
                )

            # Allow AppIntegrations service to read from the bucket
            faqs_bucket.add_to_resource_policy(
                iam.PolicyStatement(
                    principals=[iam.ServicePrincipal("app-integrations.amazonaws.com")],
                    actions=["s3:ListBucket", "s3:GetBucketLocation"],
                    resources=[faqs_bucket.bucket_arn],
                )
            )
            faqs_bucket.add_to_resource_policy(
                iam.PolicyStatement(
                    principals=[iam.ServicePrincipal("app-integrations.amazonaws.com")],
                    actions=["s3:GetObject"],
                    resources=[faqs_bucket.arn_for_objects("*")],
                )
            )

            # Deploy FAQs CSV content to the FAQs bucket (root) from assets/faqs
            faqs_asset_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "assets", "faqs")
            if use_kms:
                faqs_deployment = s3deploy.BucketDeployment(
                    self,
                    "DeployFaqsCsv",
                    destination_bucket=faqs_bucket,
                    destination_key_prefix=faqs_key_prefix,
                    sources=[s3deploy.Source.asset(faqs_asset_path)],
                    server_side_encryption=s3deploy.ServerSideEncryption.AWS_KMS,
                    server_side_encryption_aws_kms_key_id=s3_kms_key_arn,
                    memory_limit=512,
                    retain_on_delete=True,
                )
            else:
                faqs_deployment = s3deploy.BucketDeployment(
                    self,
                    "DeployFaqsCsv",
                    destination_bucket=faqs_bucket,
                    destination_key_prefix=faqs_key_prefix,
                    sources=[s3deploy.Source.asset(faqs_asset_path)],
                    server_side_encryption=s3deploy.ServerSideEncryption.AES_256,
                    memory_limit=512,
                    retain_on_delete=True,
                )
            # Retain the custom resource so Delete does not invoke the provider
            try:
                faqs_cfn = faqs_deployment.node.default_child  # type: ignore[attr-defined]
                if isinstance(faqs_cfn, cdk.CfnResource):
                    faqs_cfn.cfn_options.deletion_policy = cdk.CfnDeletionPolicy.RETAIN
                    faqs_cfn.add_override("UpdateReplacePolicy", "Retain")
            except Exception:
                pass
            # Allow the deployment Lambda to use the KMS key for uploads when enabled
            if use_kms:
                faqs_kms_key_for_deploy = kms.Key.from_key_arn(self, "FaqsBucketKmsKeyForDeploy", s3_kms_key_arn)
                faqs_kms_key_for_deploy.grant_encrypt_decrypt(faqs_deployment.handler_role)
            faqs_bucket.grant_read(faqs_deployment.handler_role, "*")
            # Deletion permissions not required since the CR is retained on delete

            def _create_assistant_resources(logical_id: str, param_logical_id: str) -> tuple[Any, ssm.StringParameter]:
                assistant_name = _sanitize_hyphen_name(
                    f"{project}-{environment_name}-assistant", fallback="connect-assistant", max_length=100
                )
                assistant_kwargs: dict[str, Any] = {
                    "name": assistant_name,
                    "type": "AGENT",
                }
                if default_kms_key_arn:
                    assistant_kwargs["server_side_encryption_configuration"] = wisdom.CfnAssistant.ServerSideEncryptionConfigurationProperty(
                        kms_key_id=default_kms_key_arn
                    )
                assistant = wisdom.CfnAssistant(self, logical_id, **assistant_kwargs)
                try:
                    assistant.tags.set_tag("AmazonConnectEnabled", "True")
                except Exception:
                    pass
                assistant_param = ssm.StringParameter(
                    self,
                    param_logical_id,
                    parameter_name=f"/connect/{project}/{environment_name}/wisdom/assistant/arn",
                    string_value=assistant.attr_assistant_arn,
                )
                assistant_param.node.add_dependency(assistant)
                return assistant, assistant_param

            def _create_minimal_assistant_param() -> ssm.StringParameter:
                _, param = _create_assistant_resources("AmazonQAssistantNoKb", "AmazonQAssistantArnParamNoKb")
                return param

            if use_kms and enable_wisdom_data_integration:
                if not wisdom_data_source_uri:
                    raise ValueError(
                        "ENABLE_WISDOM_DATA_INTEGRATION is true but WISDOM_DATA_SOURCE_URI is empty. "
                        "Provide the ARN of a supported AppIntegrations source (for example, an AppFlow flow ARN)."
                    )
                if wisdom_data_source_uri.lower().startswith("s3://"):
                    raise ValueError(
                        "AppIntegrations DataIntegration does not support S3 SourceURI values. "
                        "Provide a supported source (e.g., arn:aws:appflow:region:account:flow/name) "
                        "or disable ENABLE_WISDOM_DATA_INTEGRATION."
                    )

                data_integration_name = _sanitize_hyphen_name(
                    f"{project}-{environment_name}-faqs-source", fallback="faqs-source"
                )
                schedule_object_name = _sanitize_hyphen_name(
                    f"{project}-{environment_name}-faqs", fallback="faqs-object"
                )
                data_integration_kwargs: dict[str, Any] = {
                    "name": data_integration_name,
                    "source_uri": wisdom_data_source_uri,
                    "schedule_config": appintegrations.CfnDataIntegration.ScheduleConfigProperty(
                        object=schedule_object_name,
                        schedule_expression="rate(1 day)",
                    ),
                }
                if s3_kms_key_arn:
                    data_integration_kwargs["kms_key"] = s3_kms_key_arn

                data_integration = appintegrations.CfnDataIntegration(
                    self,
                    "FaqsS3DataIntegration",
                    **data_integration_kwargs,
                )

                kb_name = _sanitize_hyphen_name(f"{project}-{environment_name}-kb", fallback="knowledge-base")
                kb_kwargs: dict[str, Any] = {
                    "knowledge_base_type": "EXTERNAL",
                    "name": kb_name,
                    "source_configuration": wisdom.CfnKnowledgeBase.SourceConfigurationProperty(
                        app_integrations=wisdom.CfnKnowledgeBase.AppIntegrationsConfigurationProperty(
                            app_integration_arn=data_integration.attr_data_integration_arn
                        )
                    ),
                }
                if default_kms_key_arn:
                    kb_kwargs["server_side_encryption_configuration"] = wisdom.CfnKnowledgeBase.ServerSideEncryptionConfigurationProperty(
                        kms_key_id=default_kms_key_arn
                    )

                knowledge_base = wisdom.CfnKnowledgeBase(self, "AmazonQDomain", **kb_kwargs)
                knowledge_base.node.add_dependency(data_integration)
                try:
                    knowledge_base.tags.set_tag("AmazonConnectEnabled", "True")
                except Exception:
                    pass

                assistant, wisdom_assistant_param = _create_assistant_resources("AmazonQAssistant", "AmazonQAssistantArnParam")
                assistant.node.add_dependency(knowledge_base)

                assistant_association = wisdom.CfnAssistantAssociation(
                    self,
                    "AmazonQAssistantKbAssociation",
                    assistant_id=assistant.attr_assistant_id,
                    association_type="KNOWLEDGE_BASE",
                    association=wisdom.CfnAssistantAssociation.AssociationDataProperty(
                        knowledge_base_id=knowledge_base.attr_knowledge_base_id
                    ),
                )
                assistant_association.node.add_dependency(assistant)
                assistant_association.node.add_dependency(knowledge_base)
            else:
                if use_kms and not enable_wisdom_data_integration:
                    cdk.Annotations.of(self).add_warning(
                        "Amazon Q knowledge base deployment skipped because ENABLE_WISDOM_DATA_INTEGRATION is false "
                        "or no AppIntegrations source was provided. Contact flows will receive an assistant ARN, "
                        "but no knowledge base will be associated until the feature is enabled."
                    )
                wisdom_assistant_param = _create_minimal_assistant_param()

        else:
            # Fallback non-empty placeholder to avoid missing reference if Wisdom namespace unavailable
            wisdom_assistant_param = ssm.StringParameter(
                self,
                "WisdomAssistantParamPlaceholder",
                parameter_name=f"/connect/{project}/{environment_name}/wisdom/assistant/arn",
                string_value="DISABLED",
            )

        # Publish Lex alias ARNs
        # Lex V2 bot alias ARN format: arn:aws:lex:{region}:{account}:bot-alias/{botId}/{botAliasId}
        artifacts_bucket_name = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "ArtifactsBucketNameParam",
            parameter_name=f"/connect/{project}/{environment_name}/artifacts/bucket",
            simple_name=False,
        ).string_value
        artifacts_bucket = s3.Bucket.from_bucket_name(self, "ArtifactsBucketLookup", bucket_name=artifacts_bucket_name)

        # Deploy audio file to S3
        # Path is relative to repo root (two levels up from infra/stacks directory)
        audio_asset_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "assets", "audio")
        # Explicitly use SSE-KMS with the same key as the bucket to avoid
        # any cross-account default-encryption edge cases
        if use_kms:
            prompt_deployment = s3deploy.BucketDeployment(
                self,
                "DeployPrompt",
                destination_bucket=artifacts_bucket,
                destination_key_prefix="prompts",
                sources=[s3deploy.Source.asset(audio_asset_path)],
                server_side_encryption=s3deploy.ServerSideEncryption.AWS_KMS,
                server_side_encryption_aws_kms_key_id=s3_kms_key_arn,
                memory_limit=512,  # Increased from 256 to help prevent timeouts during deletion
                retain_on_delete=True,
            )
        else:
            prompt_deployment = s3deploy.BucketDeployment(
                self,
                "DeployPrompt",
                destination_bucket=artifacts_bucket,
                destination_key_prefix="prompts",
                sources=[s3deploy.Source.asset(audio_asset_path)],
                server_side_encryption=s3deploy.ServerSideEncryption.AES_256,
                memory_limit=512,
                retain_on_delete=True,
            )

        # Ensure the custom resource itself is RETAINed so CFN does not invoke the
        # provider on Delete (avoids common hangs with BucketDeployment).
        try:
            prompt_cfn = prompt_deployment.node.default_child  # type: ignore[attr-defined]
            if isinstance(prompt_cfn, cdk.CfnResource):
                prompt_cfn.cfn_options.deletion_policy = cdk.CfnDeletionPolicy.RETAIN
                prompt_cfn.add_override("UpdateReplacePolicy", "Retain")
        except Exception:
            pass

        # Grant the deployment Lambda permission to use the KMS key for uploads
        if use_kms:
            kms_key_for_deploy = kms.Key.from_key_arn(self, "ArtifactsBucketKmsKeyForDeploy", s3_kms_key_arn)
            kms_key_for_deploy.grant_encrypt_decrypt(prompt_deployment.handler_role)

        # Currently using WAV format - convert to MP3 for better AWS Connect compatibility
        # See scripts/convert-audio-to-mp3.ps1 for conversion script
        audio_file_name = "ShortMusic.wav"  # Change to "ShortMusic.mp3" after conversion
        
        prompt = connect.CfnPrompt(
            self,
            "ShortMusicPrompt",
            instance_arn=instance_arn,
            name="ShortMusicPrompt",
            description="Short music prompt",
            s3_uri=f"s3://{artifacts_bucket_name}/prompts/{audio_file_name}",
        )
        # Ensure the prompt waits for the S3 file to be deployed
        prompt.node.add_dependency(prompt_deployment)
        self.prompt_shortmusic_param = ssm.StringParameter(
            self,
            "PromptShortMusicParam",
            parameter_name=f"/connect/{project}/{environment_name}/prompt/shortmusic/arn",
            string_value=prompt.attr_prompt_arn,
        )

        # Survey contact flow (use provided template if available)
        survey_content = (
            json.dumps(survey_template) if survey_template is not None else cdk.Fn.sub('{"Version":"2019-10-30","StartAction":"a","Actions":[{"Identifier":"a","Type":"MessageParticipant","Parameters":{"Text":"Please rate your experience."},"Transitions":{"NextAction":"b","Errors":[{"NextAction":"b","ErrorType":"NoMatchingError"}]}},{"Identifier":"b","Type":"DisconnectParticipant","Parameters":{},"Transitions":{}}]}')
        )

        survey_flow = connect.CfnContactFlow(
            self,
            "SurveyFlow",
            instance_arn=instance_arn,
            name="OCFO-Survey-Flow",
            description="Post-contact survey",
            state="ACTIVE",
            type="CONTACT_FLOW",
            content=survey_content,
        )
        self.survey_flow_param = ssm.StringParameter(
            self,
            "SurveyFlowParam",
            parameter_name=f"/connect/{project}/{environment_name}/flow/survey",
            string_value=survey_flow.attr_contact_flow_arn,
        )

        # Wisdom param (if created earlier)
        self.wisdom_assistant_param = wisdom_assistant_param


