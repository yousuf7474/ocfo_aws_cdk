from aws_cdk import (
    Stack,
    aws_iam as iam,
    aws_lex as lex,
    aws_ssm as ssm,
    aws_connect as connect,
    aws_s3 as s3,
    aws_s3_deployment as s3deploy,
    aws_appintegrations as appintegrations,
    aws_kms as kms,
)
import aws_cdk as cdk
import json
import os
from typing import Any, Dict


class ExternalRefsStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn_ssm_param: str,
        survey_template: Dict[str, Any] | None = None,
        use_kms: bool = True,
        s3_kms_key_arn: str = "",
        default_kms_key_arn: str = "",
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

        # Ensure Lex V2 service-linked role exists
        # Note: Service-linked roles cannot be deleted while resources are using them.
        # Set deletion policy to RETAIN to prevent stack deletion failures.
        lex_slr = iam.CfnServiceLinkedRole(
            self,
            "LexV2ServiceLinkedRole",
            aws_service_name="lexv2.amazonaws.com",
        )
        lex_slr.cfn_options.deletion_policy = cdk.CfnDeletionPolicy.RETAIN
        service_linked_role_arn = f"arn:aws:iam::{self.account}:role/aws-service-role/lexv2.amazonaws.com/AWSServiceRoleForLexV2Bots"

        def create_bot(bot_name: str) -> tuple[lex.CfnBot, lex.CfnBotVersion, lex.CfnBotAlias]:
            bot = lex.CfnBot(
                self,
                f"{bot_name}Bot",
                name=f"{project}-{environment_name}-{bot_name}",
                role_arn=service_linked_role_arn,
                # required by L1; we'll delete the lower-cased key and set proper casing below
                data_privacy=lex.CfnBot.DataPrivacyProperty(child_directed=False),
                idle_session_ttl_in_seconds=300,
                bot_locales=[
                    lex.CfnBot.BotLocaleProperty(
                        locale_id="en_US",
                        nlu_confidence_threshold=0.4,
                        description="English",
                        slot_types=[],
                        intents=[
                            # Built-in fallback
                            lex.CfnBot.IntentProperty(
                                name="FallbackIntent",
                                parent_intent_signature="AMAZON.FallbackIntent",
                            ),
                            # Single generic intent to capture any utterance (menus/faq placeholders)
                            lex.CfnBot.IntentProperty(
                                name="MenuOrFaqIntent",
                                sample_utterances=[
                                    lex.CfnBot.SampleUtteranceProperty(utterance="option one"),
                                    lex.CfnBot.SampleUtteranceProperty(utterance="option two"),
                                    lex.CfnBot.SampleUtteranceProperty(utterance="faq"),
                                    lex.CfnBot.SampleUtteranceProperty(utterance="help"),
                                ],
                            ),
                        ],
                    )
                ],
                auto_build_bot_locales=False,
            )
            # Ensure only the correctly cased key is present
            bot.add_deletion_override("Properties.DataPrivacy.childDirected")
            bot.add_override("Properties.DataPrivacy.ChildDirected", False)

            # Create bot version "1" - this publishes the bot and makes version "1" available
            bot_version = lex.CfnBotVersion(
                self,
                f"{bot_name}BotVersion",
                bot_id=bot.attr_id,
                bot_version_locale_specification=[
                    lex.CfnBotVersion.BotVersionLocaleSpecificationProperty(
                        locale_id="en_US",
                        bot_version_locale_details=lex.CfnBotVersion.BotVersionLocaleDetailsProperty(
                            source_bot_version="DRAFT",
                        ),
                    )
                ],
            )
            bot_version.node.add_dependency(bot)

            alias = lex.CfnBotAlias(
                self,
                f"{bot_name}Alias",
                bot_alias_name=f"{bot_name}-alias",
                bot_id=bot.attr_id,
                bot_version="1",
                bot_alias_locale_settings=[
                    lex.CfnBotAlias.BotAliasLocaleSettingsItemProperty(
                        locale_id="en_US",
                        bot_alias_locale_setting=lex.CfnBotAlias.BotAliasLocaleSettingsProperty(enabled=True),
                    )
                ],
            )
            # Ensure alias is created after bot version exists
            alias.node.add_dependency(bot_version)

            return bot, bot_version, alias

        # Create three bots/aliases: OFT menu, CCU FAQ, CCU main menu
        oft_bot, oft_version, oft_alias = create_bot("oft-menu")
        ccu_faq_bot, ccu_faq_version, ccu_faq_alias = create_bot("ccu-faq")
        ccu_main_bot, ccu_main_version, ccu_main_alias = create_bot("ccu-mainmenu")
        # Service Desk main menu bot/alias (English US)
        sd_main_bot, sd_main_version, sd_main_alias = create_bot("sd-mainmenu")

        # CCU main menu (Spanish) — separate bot with es_US locale
        ccu_main_es_bot = lex.CfnBot(
            self,
            "CcuMainMenuEsBot",
            name=f"{project}-{environment_name}-ccu-mainmenu-es",
            role_arn=service_linked_role_arn,
            data_privacy=lex.CfnBot.DataPrivacyProperty(child_directed=False),
            idle_session_ttl_in_seconds=300,
            bot_locales=[
                lex.CfnBot.BotLocaleProperty(
                    locale_id="es_US",
                    nlu_confidence_threshold=0.4,
                    description="Spanish (US)",
                    slot_types=[],
                    intents=[
                        lex.CfnBot.IntentProperty(
                            name="FallbackIntent",
                            parent_intent_signature="AMAZON.FallbackIntent",
                        ),
                        lex.CfnBot.IntentProperty(
                            name="MenuOrFaqIntent",
                            sample_utterances=[
                                lex.CfnBot.SampleUtteranceProperty(utterance="opcion uno"),
                                lex.CfnBot.SampleUtteranceProperty(utterance="opcion dos"),
                                lex.CfnBot.SampleUtteranceProperty(utterance="faq"),
                                lex.CfnBot.SampleUtteranceProperty(utterance="ayuda"),
                            ],
                        ),
                    ],
                )
            ],
            auto_build_bot_locales=False,
        )
        # Ensure correct DataPrivacy key casing for the Spanish bot as well
        ccu_main_es_bot.add_deletion_override("Properties.DataPrivacy.childDirected")
        ccu_main_es_bot.add_override("Properties.DataPrivacy.ChildDirected", False)
        
        # Create bot version "1" for Spanish bot
        ccu_main_es_version = lex.CfnBotVersion(
            self,
            "CcuMainMenuEsBotVersion",
            bot_id=ccu_main_es_bot.attr_id,
            bot_version_locale_specification=[
                lex.CfnBotVersion.BotVersionLocaleSpecificationProperty(
                    locale_id="es_US",
                    bot_version_locale_details=lex.CfnBotVersion.BotVersionLocaleDetailsProperty(
                        source_bot_version="DRAFT",
                    ),
                )
            ],
        )
        ccu_main_es_version.node.add_dependency(ccu_main_es_bot)
        
        ccu_main_es_alias = lex.CfnBotAlias(
            self,
            "CcuMainMenuEsAlias",
            bot_alias_name="ccu-mainmenu-es-alias",
            bot_id=ccu_main_es_bot.attr_id,
            bot_version="1",
            bot_alias_locale_settings=[
                lex.CfnBotAlias.BotAliasLocaleSettingsItemProperty(
                    locale_id="es_US",
                    bot_alias_locale_setting=lex.CfnBotAlias.BotAliasLocaleSettingsProperty(enabled=True),
                )
            ],
        )
        # Ensure alias is created after bot version exists
        ccu_main_es_alias.node.add_dependency(ccu_main_es_version)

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
            # S3 bucket for FAQs content
            # Bucket name uses project-environment prefix (S3 bucket names are globally unique)
            #
            # IMPORTANT: For the FAQs/AppIntegrations path we cannot rely on the
            # cross-account CMK in Account A because we do not control its key
            # policy (and CloudFormation needs kms:CreateGrant on that key).
            # Instead, when use_kms=True we create a local CMK in this account
            # dedicated to the FAQs bucket and AppIntegrations.
            if use_kms:
                faqs_kms_key = kms.Key(
                    self,
                    "FaqsLocalKmsKey",
                    description="Local KMS key for FAQs S3 bucket and AppIntegrations DataIntegration",
                    enable_key_rotation=True,
                    removal_policy=cdk.RemovalPolicy.RETAIN,
                )
                faqs_bucket = s3.Bucket(
                    self,
                    "FaqsBucket",
                    bucket_name=f"{project}-{environment_name}-faqs",
                    block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
                    encryption=s3.BucketEncryption.KMS,
                    encryption_key=faqs_kms_key,
                    enforce_ssl=True,
                    versioned=True,
                    removal_policy=cdk.RemovalPolicy.RETAIN,
                )
            else:
                # Use AWS-managed KMS for S3 so AppIntegrations can reference alias/aws/s3
                faqs_kms_key = None
                faqs_bucket = s3.Bucket(
                    self,
                    "FaqsBucket",
                    bucket_name=f"{project}-{environment_name}-faqs",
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
                    destination_key_prefix="",
                    sources=[s3deploy.Source.asset(faqs_asset_path)],
                    server_side_encryption=s3deploy.ServerSideEncryption.AWS_KMS,
                    server_side_encryption_aws_kms_key_id=faqs_kms_key.key_arn,
                    memory_limit=512,
                    retain_on_delete=True,
                )
            else:
                faqs_deployment = s3deploy.BucketDeployment(
                    self,
                    "DeployFaqsCsv",
                    destination_bucket=faqs_bucket,
                    destination_key_prefix="",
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
            if use_kms and faqs_kms_key is not None:
                faqs_kms_key.grant_encrypt_decrypt(faqs_deployment.handler_role)
            faqs_bucket.grant_read(faqs_deployment.handler_role, "*")
            # Deletion permissions not required since the CR is retained on delete

            # AppIntegrations and Wisdom resources are only created when USE_KMS is enabled.
            if use_kms:
                # AppIntegrations DataIntegration pointing at the S3 bucket
                # Explicit dependency: data_integration needs bucket and KMS key to exist
                data_integration_kwargs: dict[str, Any] = {
                    "name": f"{project}-{environment_name}-faqs-s3",
                    "source_uri": f"s3://{faqs_bucket.bucket_name}",
                    # For AppIntegrations, kms_key is required. We now use the
                    # local FAQs CMK in this account so that CloudFormation can
                    # call kms:CreateGrant without needing changes in Account A.
                    "kms_key": faqs_kms_key.key_arn if faqs_kms_key is not None else None,
                }
                data_integration = appintegrations.CfnDataIntegration(
                    self,
                    "FaqsS3DataIntegration",
                    **data_integration_kwargs,
                )
                data_integration.node.add_dependency(faqs_bucket)
                data_integration.node.add_dependency(faqs_deployment)

                # Amazon Q in Connect resources (aligned with qconnect create-knowledge-base API):
                # 1) Knowledge Base (EXTERNAL) with AppIntegrations (S3) as the source
                #    Explicit dependency: knowledge base needs the DataIntegration to exist
                kb_kwargs: dict[str, Any] = {
                    "knowledge_base_type": "EXTERNAL",
                    "name": f"{project}-{environment_name}-kb",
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
                # Hint Connect that this KB can be used by the instance (tag used by console)
                try:
                    knowledge_base.tags.set_tag("AmazonConnectEnabled", "True")
                except Exception:
                    pass

                # 2) Wisdom Assistant (this is what Amazon Connect contact flows expect)
                assistant_kwargs: dict[str, Any] = {
                    "name": f"{project}-{environment_name}-assistant",
                    "type": "AGENT",
                }
                if default_kms_key_arn:
                    assistant_kwargs["server_side_encryption_configuration"] = wisdom.CfnAssistant.ServerSideEncryptionConfigurationProperty(
                        kms_key_id=default_kms_key_arn
                    )
                assistant = wisdom.CfnAssistant(self, "AmazonQAssistant", **assistant_kwargs)
                try:
                    assistant.tags.set_tag("AmazonConnectEnabled", "True")
                except Exception:
                    pass

                # 3) Associate the knowledge base to the assistant
                wisdom.CfnAssistantAssociation(
                    self,
                    "AmazonQAssistantKbAssociation",
                    assistant_id=assistant.attr_assistant_id,
                    association_type="KNOWLEDGE_BASE",
                    association=wisdom.CfnAssistantAssociation.AssociationDataProperty(
                        knowledge_base_id=knowledge_base.attr_knowledge_base_id
                    ),
                )

                # Publish the Assistant ARN to SSM for Connect flows
                wisdom_assistant_param = ssm.StringParameter(
                    self,
                    "AmazonQAssistantArnParam",
                    parameter_name=f"/connect/{project}/{environment_name}/wisdom/assistant/arn",
                    string_value=assistant.attr_assistant_arn,
                )
                wisdom_assistant_param.node.add_dependency(assistant)
            else:
                # No KMS usage requested: create a minimal Wisdom Assistant without encryption or KB
                assistant = wisdom.CfnAssistant(
                    self,
                    "AmazonQAssistantNoKb",
                    name=f"{project}-{environment_name}-assistant",
                    type="AGENT",
                )
                try:
                    assistant.tags.set_tag("AmazonConnectEnabled", "True")
                except Exception:
                    pass

                # Skip AppIntegrations/DataIntegration and KnowledgeBase when USE_KMS=false.
                # Flows only require an Assistant ARN for validation; KB can be added later when KMS is enabled.

                wisdom_assistant_param = ssm.StringParameter(
                    self,
                    "AmazonQAssistantArnParamNoKb",
                    parameter_name=f"/connect/{project}/{environment_name}/wisdom/assistant/arn",
                    string_value=assistant.attr_assistant_arn,
                )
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
        self.lex_oft_menu_alias_param = ssm.StringParameter(
            self,
            "LexOftMenuAliasParam",
            parameter_name=f"/connect/{project}/{environment_name}/lex/oft/menu/alias",
            string_value=f"arn:aws:lex:{self.region}:{self.account}:bot-alias/{oft_bot.attr_id}/{oft_alias.attr_bot_alias_id}",
        )
        self.lex_ccu_faq_alias_param = ssm.StringParameter(
            self,
            "LexCcuFaqAliasParam",
            parameter_name=f"/connect/{project}/{environment_name}/lex/ccu/faq/alias",
            string_value=f"arn:aws:lex:{self.region}:{self.account}:bot-alias/{ccu_faq_bot.attr_id}/{ccu_faq_alias.attr_bot_alias_id}",
        )
        self.lex_ccu_main_menu_param = ssm.StringParameter(
            self,
            "LexCcuMainMenuParam",
            parameter_name=f"/connect/{project}/{environment_name}/lex/ccu/mainmenu/aliasOrBot",
            string_value=f"arn:aws:lex:{self.region}:{self.account}:bot-alias/{ccu_main_bot.attr_id}/{ccu_main_alias.attr_bot_alias_id}",
        )
        self.lex_ccu_main_menu_es_param = ssm.StringParameter(
            self,
            "LexCcuMainMenuEsParam",
            parameter_name=f"/connect/{project}/{environment_name}/lex/ccu/mainmenu/es/alias",
            string_value=f"arn:aws:lex:{self.region}:{self.account}:bot-alias/{ccu_main_es_bot.attr_id}/{ccu_main_es_alias.attr_bot_alias_id}",
        )
        self.lex_sd_main_menu_param = ssm.StringParameter(
            self,
            "LexSdMainMenuParam",
            parameter_name=f"/connect/{project}/{environment_name}/lex/sd/mainmenu/alias",
            string_value=f"arn:aws:lex:{self.region}:{self.account}:bot-alias/{sd_main_bot.attr_id}/{sd_main_alias.attr_bot_alias_id}",
        )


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
            name=f"{project}-{environment_name}-ShortMusic",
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
            name=f"{project}-{environment_name}-Survey",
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


