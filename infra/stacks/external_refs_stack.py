from aws_cdk import (
    Duration,
    Stack,
    aws_iam as iam,
    aws_lex as lex,
    aws_lambda as _lambda,
    aws_logs as logs,
    aws_ssm as ssm,
    aws_connect as connect,
    aws_s3 as s3,
    aws_s3_assets as s3_assets,
    aws_s3_deployment as s3deploy,
    aws_kms as kms,
    custom_resources as cr,
)
import aws_cdk as cdk
import json
import os
import re
from typing import Any, Dict, Iterable, Mapping, Optional

try:
    from config.domain_resources import get_domain_resources, infer_domain_from_lex_folder
except ImportError:  # pragma: no cover - fallback when importing via package
    from infra.config.domain_resources import (  # type: ignore
        get_domain_resources,
        infer_domain_from_lex_folder,
    )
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
    from ..config.lex_specs import (
        LEX_BOT_SPECS,
        LexAliasSpec,
        LexBotSpec,
        get_lex_bot_specs_for_domain,
    )
except ImportError:
    try:
        from infra.config.lex_specs import (  # type: ignore
            LEX_BOT_SPECS,
            LexAliasSpec,
            LexBotSpec,
            get_lex_bot_specs_for_domain,
        )
    except ImportError:
        from config.lex_specs import (  # type: ignore
            LEX_BOT_SPECS,
            LexAliasSpec,
            LexBotSpec,
            get_lex_bot_specs_for_domain,
        )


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
    """
    Discover Lex bot exports from the lex_bots directory.
    
    Returns a dictionary keyed by bot name (from Bot.json) for matching with lex_specs.py.
    Also includes the original bot identifier for reference.
    """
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
        # Use bot name for matching with lex_specs.py (not the identifier which is the Lex bot ID)
        bot_name = bot_doc.get("name")
        identifier = bot_doc.get("identifier")
        if not bot_name:
            continue
        exports[bot_name] = {
            "path": folder,
            "identifier": identifier,  # Keep original Lex bot ID for reference
            "idle_session_ttl": bot_doc.get("idleSessionTTLInSeconds", 300),
            "locales": _discover_lex_locales(bot_root),
            "kb_references": _discover_kb_references(bot_root),
        }
    return exports


def _discover_kb_references(bot_root: str) -> Dict[str, list[Dict[str, Any]]]:
    kb_refs: Dict[str, list[Dict[str, Any]]] = {}
    locales_dir = os.path.join(bot_root, "BotLocales")
    if not os.path.isdir(locales_dir):
        return kb_refs
    for locale_id in os.listdir(locales_dir):
        intents_dir = os.path.join(locales_dir, locale_id, "Intents")
        if not os.path.isdir(intents_dir):
            continue
        for entry in os.listdir(intents_dir):
            intent_path = os.path.join(intents_dir, entry, "Intent.json")
            if not os.path.isfile(intent_path):
                continue
            try:
                with open(intent_path, "r", encoding="utf-8") as f:
                    intent_doc = json.load(f)
            except Exception:
                continue
            qna_config = intent_doc.get("qnAIntentConfiguration")
            if not isinstance(qna_config, dict):
                continue
            ds_config = qna_config.get("dataSourceConfiguration") or {}
            kb_store_config = ds_config.get("bedrockKnowledgeStoreConfiguration") or {}
            kb_arn = kb_store_config.get("bedrockKnowledgeBaseArn")
            if not kb_arn:
                continue
            kb_refs.setdefault(locale_id, []).append(
                {
                    "intent_name": intent_doc.get("name"),
                    "legacy_kb_arn": kb_arn,
                    "model_arn": (qna_config.get("bedrockModelConfiguration") or {}).get("modelArn"),
                }
            )
    return kb_refs


class ExternalRefsStack(Stack):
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
        survey_template: Dict[str, Any] | None = None,
        use_kms: bool = True,
        s3_kms_key_arn: str = "",
        default_kms_key_arn: str = "",
        lex_alias_whitelist: Iterable[str] | None = None,
        knowledge_base_arns_by_slug: Mapping[str, str] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self._lex_kb_link_provider: Optional[cr.Provider] = None

        domain_resources = get_domain_resources(domain)
        
        # Build knowledge base ARNs by looking up SSM parameters within this Stack context
        self._knowledge_base_arns: Dict[str, str] = {}
        if knowledge_base_arns_by_slug:
            self._knowledge_base_arns = dict(knowledge_base_arns_by_slug)
        elif domain_resources.knowledge_bases:
            for spec in domain_resources.knowledge_bases:
                param_path = f"/connect/{project}/{environment_name}/bedrock/kb/{spec.slug}/arn"
                kb_arn = ssm.StringParameter.value_for_string_parameter(self, param_path)
                self._knowledge_base_arns[spec.slug] = kb_arn
        if domain_resources.slug != domain:
            raise ValueError(
                f"ExternalRefsStack received mismatched domain '{domain}' (resources define '{domain_resources.slug}')."
            )
        self._domain_resources = domain_resources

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
                ignore_error_codes_matching="AccessDenied|InvalidInput|InvalidInputException|EntityAlreadyExists",
            ),
            on_update=cr.AwsSdkCall(
                service="IAM",
                action="createServiceLinkedRole",
                parameters={"AWSServiceName": "lexv2.amazonaws.com"},
                physical_resource_id=cr.PhysicalResourceId.of("EnsureLexV2ServiceLinkedRole"),
                ignore_error_codes_matching="AccessDenied|InvalidInput|InvalidInputException|EntityAlreadyExists",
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

        lex_bots_path = os.path.join(os.path.dirname(__file__), "..", "..", "lex_bots")
        print(f"[DEBUG] Looking for lex_bots at: {os.path.abspath(lex_bots_path)}")
        print(f"[DEBUG] Path exists: {os.path.isdir(lex_bots_path)}")
        lex_exports = _discover_lex_exports(lex_bots_path)
        print(f"[DEBUG] Discovered {len(lex_exports)} lex bot exports: {list(lex_exports.keys())}")
        filtered_exports: Dict[str, Dict[str, Any]] = {}
        for identifier, metadata in lex_exports.items():
            folder_name = os.path.basename(metadata["path"])
            inferred = infer_domain_from_lex_folder(folder_name)
            if inferred is None:
                raise ValueError(
                    f"Lex export folder '{folder_name}' does not match any domain prefixes. "
                    "Update lex_folder_prefixes or move the folder."
                )
            if inferred == domain_resources.slug:
                filtered_exports[identifier] = metadata
                print(f"[DEBUG] Bot '{identifier}' matched domain '{domain_resources.slug}'")
        lex_exports = filtered_exports
        print(f"[DEBUG] Filtered to {len(lex_exports)} bots for domain '{domain_resources.slug}': {list(lex_exports.keys())}")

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

        def _create_bot_from_spec(
            bot_spec: LexBotSpec,
            bot_name_override: str | None = None,
        ) -> tuple[lex.CfnBot, lex.CfnBotVersion, tuple[str, ...], Dict[str, list[Dict[str, Any]]]]:
            export_meta = lex_exports.get(bot_spec.bot_id) if bot_spec.bot_id else None
            if export_meta:
                print(f"[DEBUG] ✓ Bot '{bot_spec.bot_id}' FOUND in exports - will use S3 import with {len(export_meta.get('locales', []))} locales")
            else:
                print(f"[DEBUG] ✗ Bot '{bot_spec.bot_id}' NOT FOUND in exports (available: {list(lex_exports.keys())}) - using FALLBACK with 2 intents")

            # Use override name if provided, otherwise use the spec's bot_name_suffix
            desired_bot_name = bot_name_override or bot_spec.bot_name_suffix or bot_spec.logical_name or "lex-bot"
            bot_name = _sanitize_lex_name(desired_bot_name, fallback=desired_bot_name)
            locales = export_meta["locales"] if export_meta and export_meta.get("locales") else bot_spec.locales
            kb_refs = export_meta.get("kb_references", {}) if export_meta else {}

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
            return bot, bot_version, locales, kb_refs

        def _create_alias(
            bot_spec: LexBotSpec,
            alias_spec: LexAliasSpec,
            bot: lex.CfnBot,
            bot_version: lex.CfnBotVersion,
            locales: tuple[str, ...],
        ) -> tuple[ssm.StringParameter, lex.CfnBotAlias]:
            alias_name = _sanitize_lex_name(alias_spec.alias_name, fallback=alias_spec.alias_name or "lex-alias")
            alias = lex.CfnBotAlias(
                self,
                f"{bot_spec.logical_name}{alias_spec.alias_name.replace('-', '').title()}Alias",
                bot_alias_name=alias_name,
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

        # Get domain-specific Lex bot specs
        domain_bot_specs = get_lex_bot_specs_for_domain(domain)
        
        previous_bot_resource = None
        for bot_spec in domain_bot_specs:
            alias_specs = (
                bot_spec.alias_specs
                if allowed_alias_keys is None
                else tuple(alias for alias in bot_spec.alias_specs if alias.key in allowed_alias_keys)
            )
            if not alias_specs:
                continue
            # Add project suffix to bot name for uniqueness across instances
            bot_name_with_project = f"{bot_spec.bot_name_suffix}-{project}-{environment_name}"
            bot, bot_version, locales, kb_refs = _create_bot_from_spec(bot_spec, bot_name_override=bot_name_with_project)
            if previous_bot_resource:
                # Serialize Lex bot creation to reduce concurrent BuildBotLocale calls and avoid account-level quota errors
                bot.node.add_dependency(previous_bot_resource)
            previous_bot_resource = bot
            self._schedule_kb_link_updates(bot_spec, bot, bot_version, kb_refs)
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
                instance_id=instance_arn,  # CfnIntegrationAssociation expects full instance ARN
                integration_arn=alias_resource.attr_arn,
                integration_type="LEX_BOT",
            )
            association.node.add_dependency(alias_resource)

        # Publish Lex alias ARNs
        # Lex V2 bot alias ARN format: arn:aws:lex:{region}:{account}:bot-alias/{botId}/{botAliasId}
        
        # Create artifacts bucket for Connect assets (audio prompts, etc.)
        # Use a DNS-compliant name with account and region for uniqueness
        artifacts_bucket_name = f"{project}-{environment_name}-connect-artifacts-{self.account}-{self.region}".lower()
        # Ensure DNS compliance (max 63 chars, only lowercase alphanumeric and hyphens)
        artifacts_bucket_name = re.sub(r"[^a-z0-9-]", "-", artifacts_bucket_name)
        artifacts_bucket_name = re.sub(r"-{2,}", "-", artifacts_bucket_name).strip("-")[:63]
        
        if use_kms and s3_kms_key_arn:
            encryption_key = kms.Key.from_key_arn(self, "ArtifactsBucketKmsKey", s3_kms_key_arn)
            artifacts_bucket = s3.Bucket(
                self,
                "ConnectArtifactsBucket",
                bucket_name=artifacts_bucket_name,
                encryption=s3.BucketEncryption.KMS,
                encryption_key=encryption_key,
                block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
                enforce_ssl=True,
                versioned=True,
                removal_policy=cdk.RemovalPolicy.RETAIN,
                auto_delete_objects=False,
            )
        else:
            artifacts_bucket = s3.Bucket(
                self,
                "ConnectArtifactsBucket",
                bucket_name=artifacts_bucket_name,
                encryption=s3.BucketEncryption.S3_MANAGED,
                block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
                enforce_ssl=True,
                versioned=True,
                removal_policy=cdk.RemovalPolicy.RETAIN,
                auto_delete_objects=False,
            )
        
        # Publish bucket name to SSM for reference by other stacks/scripts
        # Use Custom Resource to handle existing parameters (put with overwrite)
        artifacts_bucket_param_name = f"/connect/{project}/{environment_name}/artifacts/bucket"
        cr.AwsCustomResource(
            self,
            "ArtifactsBucketNameParam",
            on_create=cr.AwsSdkCall(
                service="SSM",
                action="putParameter",
                parameters={
                    "Name": artifacts_bucket_param_name,
                    "Value": artifacts_bucket.bucket_name,
                    "Type": "String",
                    "Overwrite": True,
                    "Description": f"Connect artifacts bucket for {project}/{environment_name}",
                },
                physical_resource_id=cr.PhysicalResourceId.of(artifacts_bucket_param_name),
            ),
            on_update=cr.AwsSdkCall(
                service="SSM",
                action="putParameter",
                parameters={
                    "Name": artifacts_bucket_param_name,
                    "Value": artifacts_bucket.bucket_name,
                    "Type": "String",
                    "Overwrite": True,
                    "Description": f"Connect artifacts bucket for {project}/{environment_name}",
                },
                physical_resource_id=cr.PhysicalResourceId.of(artifacts_bucket_param_name),
            ),
            # Don't delete on stack deletion - retain for reuse
            on_delete=cr.AwsSdkCall(
                service="SSM",
                action="getParameter",
                parameters={"Name": artifacts_bucket_param_name},
                physical_resource_id=cr.PhysicalResourceId.of(artifacts_bucket_param_name),
                ignore_error_codes_matching="ParameterNotFound",
            ),
            policy=cr.AwsCustomResourcePolicy.from_statements(
                [
                    iam.PolicyStatement(
                        actions=["ssm:PutParameter", "ssm:GetParameter", "ssm:DeleteParameter"],
                        resources=[f"arn:aws:ssm:{self.region}:{self.account}:parameter{artifacts_bucket_param_name}"],
                    )
                ]
            ),
            install_latest_aws_sdk=False,
        )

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

    def _get_kb_link_provider(self) -> cr.Provider:
        if self._lex_kb_link_provider:
            return self._lex_kb_link_provider

        linker_fn = _lambda.Function(
            self,
            "LexKbLinkerFunction",
            runtime=_lambda.Runtime.PYTHON_3_11,
            handler="app.handler",
            timeout=Duration.minutes(5),
            code=_lambda.Code.from_asset(
                os.path.join(os.path.dirname(__file__), "..", "..", "lambda", "lex_kb_linker")
            ),
        )
        linker_fn.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "lex:ListIntents",
                    "lex:DescribeIntent",
                    "lex:UpdateIntent",
                ],
                resources=["*"],
            )
        )

        self._lex_kb_link_provider = cr.Provider(
            self,
            "LexKbLinkProvider",
            on_event_handler=linker_fn,
            log_retention=logs.RetentionDays.ONE_WEEK,
        )
        return self._lex_kb_link_provider

    def _schedule_kb_link_updates(
        self,
        bot_spec: LexBotSpec,
        bot: lex.CfnBot,
        bot_version: lex.CfnBotVersion,
        kb_refs: Mapping[str, list[Dict[str, Any]]],
    ) -> None:
        if not kb_refs:
            return
        if not self._knowledge_base_arns:
            raise ValueError(
                f"Lex bot '{bot_spec.logical_name}' references a Bedrock knowledge base but no knowledge_base_arns were provided."
            )

        locale_updates: list[Dict[str, Any]] = []
        for locale_id, entries in kb_refs.items():
            intents_payload: list[Dict[str, Any]] = []
            for entry in entries:
                legacy_arn = entry.get("legacy_kb_arn")
                if not legacy_arn:
                    continue
                slug = self._domain_resources.legacy_kb_arn_map.get(legacy_arn)
                if not slug:
                    raise ValueError(
                        f"Unmapped Bedrock knowledge base ARN '{legacy_arn}' referenced by bot '{bot_spec.logical_name}'."
                    )
                kb_arn = self._knowledge_base_arns.get(slug)
                if not kb_arn:
                    raise ValueError(
                        f"No deployed knowledge base found for slug '{slug}' (bot '{bot_spec.logical_name}')."
                    )
                intents_payload.append(
                    {
                        "IntentName": entry.get("intent_name"),
                        "KnowledgeBaseArn": kb_arn,
                        "ModelArn": entry.get("model_arn"),
                    }
                )
            if intents_payload:
                locale_updates.append({"LocaleId": locale_id, "Intents": intents_payload})

        if not locale_updates:
            return

        provider = self._get_kb_link_provider()
        kb_link = cdk.CustomResource(
            self,
            f"{bot_spec.logical_name}KbLink",
            service_token=provider.service_token,
            properties={
                "BotId": bot.attr_id,
                "LocaleUpdates": locale_updates,
            },
        )
        kb_link.node.add_dependency(bot)
        bot_version.node.add_dependency(kb_link)


