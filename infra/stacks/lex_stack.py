"""
Lex Bots Stack for Amazon Connect.

Deploys Lex V2 bots from resources/lexbots folder using CDK.
Each bot folder should contain:
- deploy.json: Deployment configuration (alias name, etc.)
- expanded/Bot.json: Bot definition
- expanded/BotLocales/{locale}/: Locale definitions with intents and slots
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

import aws_cdk as cdk
from aws_cdk import Stack, aws_lex as lex, aws_iam as iam, aws_ssm as ssm, aws_connect as connect

try:
    from ..utils.resource_discovery import (
        discover_lexbots,
        LexBotDefinition,
        RESOURCES_DIR,
        convert_arn_ssm_mappings_to_target,
    )
    from ..utils.ssm_helpers import ensure_ssm_placeholder
except ImportError:
    from utils.resource_discovery import (  # type: ignore
        discover_lexbots,
        LexBotDefinition,
        RESOURCES_DIR,
        convert_arn_ssm_mappings_to_target,
    )
    from utils.ssm_helpers import ensure_ssm_placeholder  # type: ignore


def _load_json(path: str) -> Dict[str, Any]:
    """Load JSON file safely."""
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"[LexBotsStack] WARNING: Failed to load JSON from {path}: {e}")
        return {}


def _safe_logical_id(name: str) -> str:
    """Convert a name to a safe CloudFormation logical ID."""
    # Remove special characters, keep alphanumeric
    safe = re.sub(r"[^a-zA-Z0-9]", "", name)
    # Ensure starts with letter
    if safe and not safe[0].isalpha():
        safe = "Bot" + safe
    return safe or "UnnamedBot"


class LexBotsStack(Stack):
    """
    Deploys Lex V2 bots from resources/lexbots folder.
    
    Creates:
    - CfnBot for each bot
    - CfnBotVersion after bot is configured
    - CfnBotAlias for each alias
    - CfnIntegrationAssociation to connect bot to Connect instance
    - SSM parameters with alias ARNs
    """

    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        domain: str,
        connect_instance_arn: str | None = None,
        lambda_params_by_name: Dict[str, str] | None = None,
        bot_whitelist: List[str] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self._project = project
        self._environment_name = environment_name
        self._domain = domain
        self._connect_instance_arn = connect_instance_arn
        self._lambda_params = lambda_params_by_name or {}
        
        # Load ARN->SSM mappings for replacing hardcoded ARNs
        self._arn_ssm_mappings = convert_arn_ssm_mappings_to_target(project, environment_name)

        # Storage for bot references
        self.bot_alias_arns: Dict[str, str] = {}  # bot_folder -> alias ARN token
        self.bot_alias_params: Dict[str, ssm.StringParameter] = {}  # bot_folder -> SSM param
        self.lex_ssm_by_bot: Dict[str, str] = {}  # bot_folder -> SSM path

        # Create IAM role for Lex bots
        lex_role = iam.Role(
            self,
            "LexBotRole",
            assumed_by=iam.ServicePrincipal("lexv2.amazonaws.com"),
            description="IAM role for Lex V2 bots",
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("AmazonLexFullAccess"),
            ],
        )

        # Add Polly permissions for voice
        lex_role.add_to_policy(
            iam.PolicyStatement(
                actions=["polly:SynthesizeSpeech"],
                resources=["*"],
            )
        )

        # Discover bots
        discovered_bots = discover_lexbots()
        print(f"[LexBotsStack] Discovered {len(discovered_bots)} Lex bots")

        # Filter bots by domain if whitelist provided
        if bot_whitelist:
            discovered_bots = [b for b in discovered_bots if b.folder_name in bot_whitelist]
            print(f"[LexBotsStack] Filtered to {len(discovered_bots)} bots by whitelist")

        # Filter bots by domain prefix
        domain_upper = domain.upper()
        domain_prefixes = {
            "ocio": ["OCIO", "SD-", "Servicedesk"],
            "oft": ["OFT", "CCU", "UProperty"],
            "ofos": ["OFOS", "DIFS"],
            "otr": ["OTR"],
        }
        prefixes = domain_prefixes.get(domain.lower(), [domain_upper])

        filtered_bots = []
        for bot in discovered_bots:
            folder_upper = bot.folder_name.upper()
            for prefix in prefixes:
                if prefix.upper() in folder_upper:
                    filtered_bots.append(bot)
                    break
            # Also include callback/common bots
            if "CALLBACK" in folder_upper and domain.upper() in folder_upper:
                if bot not in filtered_bots:
                    filtered_bots.append(bot)

        print(f"[LexBotsStack] Deploying {len(filtered_bots)} bots for domain '{domain}'")

        # Deploy each bot
        for bot_def in filtered_bots:
            self._deploy_bot(bot_def, lex_role)

    def _has_unsupported_qna_intent(self, expanded_path: str) -> bool:
        """Check if bot has AMAZON.QnAIntent with Bedrock KB (not supported by CDK)."""
        locales_path = os.path.join(expanded_path, "BotLocales")
        if not os.path.isdir(locales_path):
            return False
        
        for locale_id in os.listdir(locales_path):
            intents_path = os.path.join(locales_path, locale_id, "Intents")
            if not os.path.isdir(intents_path):
                continue
            
            for intent_folder in os.listdir(intents_path):
                intent_json_path = os.path.join(intents_path, intent_folder, "Intent.json")
                intent_json = _load_json(intent_json_path)
                if not intent_json:
                    continue
                
                # Check if this is a QnA intent with Bedrock KB
                if intent_json.get("parentIntentSignature") == "AMAZON.QnAIntent":
                    qna_config = intent_json.get("qnAIntentConfiguration", {})
                    if qna_config:
                        data_source_config = qna_config.get("dataSourceConfiguration", {})
                        if data_source_config and data_source_config.get("bedrockKnowledgeStoreConfiguration"):
                            return True
        return False

    def _deploy_bot(self, bot_def: LexBotDefinition, lex_role: iam.IRole) -> None:
        """Deploy a single Lex bot."""
        folder_name = bot_def.folder_name
        logical_id = _safe_logical_id(folder_name)
        
        expanded_path = os.path.join(RESOURCES_DIR, "lexbots", folder_name, "expanded")
        bot_json_path = os.path.join(expanded_path, "Bot.json")
        deploy_json_path = os.path.join(RESOURCES_DIR, "lexbots", folder_name, "deploy.json")

        bot_config = _load_json(bot_json_path)
        deploy_config = _load_json(deploy_json_path)

        if not bot_config:
            print(f"[LexBotsStack] Skipping {folder_name}: No Bot.json found")
            return
        
        # Check for unsupported QnA intent with Bedrock KB
        if self._has_unsupported_qna_intent(expanded_path):
            print(f"[LexBotsStack] SKIPPING {folder_name}: Uses AMAZON.QnAIntent with Bedrock KB (not supported by CDK)")
            print(f"[LexBotsStack]    -> This bot must be created manually via AWS Console or CLI")
            
            # Try to look up the actual bot ARN from AWS (in case it was already created manually)
            alias_name = deploy_config.get("aliasName", "dev") if deploy_config else "dev"
            bot_name = bot_config.get("name", folder_name)
            
            try:
                from infra.utils.ssm_helpers import lookup_lex_bot_alias_arn
                actual_arn = lookup_lex_bot_alias_arn(bot_name, alias_name)
                
                if actual_arn:
                    # Bot exists in AWS - use its actual ARN
                    self.bot_alias_arns[folder_name] = actual_arn
                    print(f"[LexBotsStack]    -> Found existing bot ARN: {actual_arn[:80]}...")
                else:
                    # Bot doesn't exist yet - create an SSM placeholder for later
                    ssm_path = f"/connect/{self._project}/{self._environment_name}/lex/{folder_name}/aliases/{alias_name}/arn"
                    placeholder_arn = f"arn:aws:lex:us-east-1:000000000000:bot-alias/PLACEHOLDER/{folder_name}"
                    
                    ensure_ssm_placeholder(
                        ssm_path,
                        placeholder_value=placeholder_arn,
                        description=f"PLACEHOLDER: Lex bot {folder_name} uses AMAZON.QnAIntent with Bedrock KB - create manually and update this param"
                    )
                    # Store the placeholder ARN directly (not the SSM path)
                    self.bot_alias_arns[folder_name] = placeholder_arn
                    self.lex_ssm_by_bot[folder_name] = ssm_path  # Keep for reference only
                    print(f"[LexBotsStack]    -> Bot not found in AWS, using placeholder ARN")
            except Exception as e:
                print(f"[LexBotsStack]    -> Warning: Could not lookup bot: {e}")
                # Use placeholder ARN as fallback
                placeholder_arn = f"arn:aws:lex:us-east-1:000000000000:bot-alias/PLACEHOLDER/{folder_name}"
                self.bot_alias_arns[folder_name] = placeholder_arn
            
            return

        bot_name = bot_config.get("name", folder_name)
        alias_name = deploy_config.get("aliasName", "dev")

        # Load locales
        locales_path = os.path.join(expanded_path, "BotLocales")
        bot_locale_settings = []

        if os.path.isdir(locales_path):
            for locale_id in os.listdir(locales_path):
                locale_path = os.path.join(locales_path, locale_id)
                if not os.path.isdir(locale_path):
                    continue

                locale_json = _load_json(os.path.join(locale_path, "BotLocale.json"))
                nlu_threshold = locale_json.get("nluConfidenceThreshold", 0.4)

                # Load intents for this locale
                intents = self._load_intents(locale_path, logical_id, locale_id)

                # Load slot types for this locale
                slot_types = self._load_slot_types(locale_path, logical_id, locale_id)

                bot_locale_settings.append(
                    lex.CfnBot.BotLocaleProperty(
                        locale_id=locale_id,
                        nlu_confidence_threshold=nlu_threshold,
                        intents=intents,
                        slot_types=slot_types if slot_types else None,
                        voice_settings=lex.CfnBot.VoiceSettingsProperty(
                            voice_id="Joanna",
                        ) if locale_id.startswith("en") else None,
                    )
                )

        if not bot_locale_settings:
            print(f"[LexBotsStack] Skipping {folder_name}: No locales found")
            return

        # Create the bot
        # Collect locale IDs for later use
        locale_ids = [locale_id for locale_id in os.listdir(locales_path) if os.path.isdir(os.path.join(locales_path, locale_id))]

        cfn_bot = lex.CfnBot(
            self,
            f"{logical_id}Bot",
            name=f"{self._project}-{bot_name}",
            role_arn=lex_role.role_arn,
            data_privacy={"ChildDirected": False},
            idle_session_ttl_in_seconds=bot_config.get("idleSessionTTLInSeconds", 300),
            description=bot_config.get("description") or f"Lex bot for {folder_name}",
            auto_build_bot_locales=True,
            bot_locales=bot_locale_settings,
            test_bot_alias_settings=lex.CfnBot.TestBotAliasSettingsProperty(
                bot_alias_locale_settings=[
                    lex.CfnBot.BotAliasLocaleSettingsItemProperty(
                        bot_alias_locale_setting=lex.CfnBot.BotAliasLocaleSettingsProperty(
                            enabled=True,
                        ),
                        locale_id=lid,
                    )
                    for lid in locale_ids
                ],
            ),
        )

        # Create bot version
        cfn_bot_version = lex.CfnBotVersion(
            self,
            f"{logical_id}Version",
            bot_id=cfn_bot.attr_id,
            bot_version_locale_specification=[
                lex.CfnBotVersion.BotVersionLocaleSpecificationProperty(
                    bot_version_locale_details=lex.CfnBotVersion.BotVersionLocaleDetailsProperty(
                        source_bot_version="DRAFT",
                    ),
                    locale_id=lid,
                )
                for lid in locale_ids
            ],
        )
        cfn_bot_version.add_dependency(cfn_bot)

        # Create bot alias
        cfn_bot_alias = lex.CfnBotAlias(
            self,
            f"{logical_id}Alias",
            bot_id=cfn_bot.attr_id,
            bot_alias_name=alias_name,
            bot_version=cfn_bot_version.attr_bot_version,
            bot_alias_locale_settings=[
                lex.CfnBotAlias.BotAliasLocaleSettingsItemProperty(
                    bot_alias_locale_setting=lex.CfnBotAlias.BotAliasLocaleSettingsProperty(
                        enabled=True,
                    ),
                    locale_id=lid,
                )
                for lid in locale_ids
            ],
        )
        cfn_bot_alias.add_dependency(cfn_bot_version)

        # Store alias ARN
        alias_arn = cfn_bot_alias.attr_arn
        self.bot_alias_arns[folder_name] = alias_arn

        # Associate Lex bot with Connect instance (required for flows to use the bot)
        if self._connect_instance_arn:
            integration = connect.CfnIntegrationAssociation(
                self,
                f"{logical_id}ConnectIntegration",
                instance_id=self._connect_instance_arn,
                integration_arn=alias_arn,
                integration_type="LEX_BOT",
            )
            integration.add_dependency(cfn_bot_alias)
            print(f"[LexBotsStack] Associated bot with Connect instance: {bot_name}")

        # SSM parameter creation is disabled - we now pass direct ARN tokens between stacks
        # This avoids CloudFormation conflicts with SSM parameters created by previous deployments
        # The bot_alias_arns dictionary (populated above) contains the direct CDK tokens
        ssm_path = f"/connect/{self._project}/{self._environment_name}/lex/{folder_name}/aliases/{alias_name}/arn"
        self.lex_ssm_by_bot[folder_name] = ssm_path  # Store path for reference, but don't create SSM param

        print(f"[LexBotsStack] Created bot: {bot_name} (ARN token stored directly, no SSM param)")

    def _load_intents(self, locale_path: str, bot_logical_id: str, locale_id: str) -> List[lex.CfnBot.IntentProperty]:
        """Load intents from the locale folder."""
        intents_path = os.path.join(locale_path, "Intents")
        if not os.path.isdir(intents_path):
            # No intents folder - create a minimal fallback intent
            return [
                lex.CfnBot.IntentProperty(
                    name="FallbackIntent",
                    parent_intent_signature="AMAZON.FallbackIntent",
                )
            ]

        result = []
        has_fallback_intent = False
        
        for intent_folder in os.listdir(intents_path):
            intent_path = os.path.join(intents_path, intent_folder)
            if not os.path.isdir(intent_path):
                continue

            intent_json = _load_json(os.path.join(intent_path, "Intent.json"))
            if not intent_json:
                continue

            intent_name = intent_json.get("name", intent_folder)
            parent_signature = intent_json.get("parentIntentSignature", "")
            
            # Check for conflicts with built-in intent names
            # Built-in intents: AMAZON.QnAIntent, AMAZON.FallbackIntent, etc.
            # If intent name conflicts with built-in name, rename it (EXCEPT FallbackIntent which must keep its name)
            if parent_signature and parent_signature != "AMAZON.FallbackIntent":
                # Extract the built-in intent name (e.g., "AMAZON.QnAIntent" -> "QnAIntent")
                builtin_name = parent_signature.split(".")[-1] if "." in parent_signature else ""
                # If intent name matches built-in name (case-insensitive), rename it to avoid conflict
                if intent_name.upper() == builtin_name.upper() or intent_name.upper() == builtin_name.upper().replace("INTENT", ""):
                    # Rename to avoid conflict: QNAIntent -> FAQIntent, QnAIntent -> FAQIntent
                    if "QNA" in intent_name.upper() or "QNA" in builtin_name.upper():
                        original_name = intent_name
                        intent_name = "FAQIntent"
                        print(f"[LexBotsStack] WARNING: Renamed intent '{original_name}' to '{intent_name}' to avoid conflict with built-in '{parent_signature}'")
                    else:
                        original_name = intent_name
                        intent_name = f"Custom{intent_name}"
                        print(f"[LexBotsStack] WARNING: Renamed intent '{original_name}' to '{intent_name}' to avoid conflict with built-in '{parent_signature}'")
            
            # Load slots for this intent
            slots = self._load_slots(intent_path, bot_logical_id, locale_id, intent_name)

            # Build sample utterances (handle None case)
            sample_utterances = []
            raw_utterances = intent_json.get("sampleUtterances") or []
            for utterance in raw_utterances:
                if isinstance(utterance, dict) and "utterance" in utterance:
                    sample_utterances.append(
                        lex.CfnBot.SampleUtteranceProperty(utterance=utterance["utterance"])
                    )
                elif isinstance(utterance, str):
                    sample_utterances.append(
                        lex.CfnBot.SampleUtteranceProperty(utterance=utterance)
                    )

            # Check if this is a fallback intent
            is_fallback = intent_name.lower() == "fallbackintent" or parent_signature == "AMAZON.FallbackIntent"
            
            if is_fallback:
                has_fallback_intent = True

            intent_props: Dict[str, Any] = {
                "name": intent_name,
                "sample_utterances": sample_utterances if sample_utterances else None,
            }

            if is_fallback:
                intent_props["parent_intent_signature"] = "AMAZON.FallbackIntent"
                intent_props["sample_utterances"] = None  # Fallback intent doesn't need utterances
            elif parent_signature:
                # Set parent intent signature for other built-in intents (e.g., AMAZON.QnAIntent)
                intent_props["parent_intent_signature"] = parent_signature
                
                # Note: AMAZON.QnAIntent with Bedrock Knowledge Base is NOT fully supported by CDK.
                # Bots with QnA intents using Bedrock KB are skipped entirely in _deploy_bot().

            if slots:
                intent_props["slots"] = slots
                # Build slot priorities - slots are SlotProperty objects, access .name attribute
                slot_priorities = []
                for idx, slot in enumerate(slots, start=1):
                    slot_priorities.append(
                        lex.CfnBot.SlotPriorityProperty(
                            priority=idx,
                            slot_name=slot.name,
                        )
                    )
                intent_props["slot_priorities"] = slot_priorities

            result.append(lex.CfnBot.IntentProperty(**intent_props))

        # Ensure fallback intent exists - every Lex bot locale MUST have one
        if not has_fallback_intent:
            print(f"[LexBotsStack] WARNING: No FallbackIntent found in {locale_path}, adding default one")
            result.append(
                lex.CfnBot.IntentProperty(
                    name="FallbackIntent",
                    parent_intent_signature="AMAZON.FallbackIntent",
                )
            )

        return result

    def _load_slots(self, intent_path: str, bot_logical_id: str, locale_id: str, intent_name: str) -> List[lex.CfnBot.SlotProperty]:
        """Load slots from the intent folder."""
        slots_path = os.path.join(intent_path, "Slots")
        if not os.path.isdir(slots_path):
            return []

        result = []
        for slot_folder in os.listdir(slots_path):
            slot_path = os.path.join(slots_path, slot_folder)
            if not os.path.isdir(slot_path):
                continue

            slot_json = _load_json(os.path.join(slot_path, "Slot.json"))
            if not slot_json:
                continue

            slot_name = slot_json.get("name", slot_folder)
            slot_type = slot_json.get("slotTypeName", "AMAZON.AlphaNumeric")

            # Map common slot types
            if slot_type.lower() in ("yesnoslot", "yesno"):
                slot_type = "AMAZON.AlphaNumeric"

            # Build value elicitation setting
            value_elicitation = slot_json.get("valueElicitationSetting", {})
            prompts = value_elicitation.get("promptSpecification", {})
            slot_constraint = value_elicitation.get("slotConstraint", "Required")
            
            prompt_messages = []
            # Note: AWS exports use "messageGroupsList" not "messageGroups"
            message_groups = prompts.get("messageGroupsList") or prompts.get("messageGroups") or []
            for msg in message_groups:
                message = msg.get("message", {})
                # Handle SSML messages first (for voice bots)
                if "ssmlMessage" in message and message["ssmlMessage"]:
                    ssml_value = message["ssmlMessage"].get("value", "")
                    if ssml_value:
                        prompt_messages.append(
                            lex.CfnBot.MessageGroupProperty(
                                message=lex.CfnBot.MessageProperty(
                                    ssml_message=lex.CfnBot.SSMLMessageProperty(
                                        value=ssml_value
                                    )
                                )
                            )
                        )
                elif "plainTextMessage" in message and message["plainTextMessage"]:
                    prompt_messages.append(
                        lex.CfnBot.MessageGroupProperty(
                            message=lex.CfnBot.MessageProperty(
                                plain_text_message=lex.CfnBot.PlainTextMessageProperty(
                                    value=message["plainTextMessage"].get("value", "Please provide a value.")
                                )
                            )
                        )
                    )

            if not prompt_messages:
                prompt_messages = [
                    lex.CfnBot.MessageGroupProperty(
                        message=lex.CfnBot.MessageProperty(
                            plain_text_message=lex.CfnBot.PlainTextMessageProperty(
                                value=f"Please provide {slot_name}."
                            )
                        )
                    )
                ]

            # Get max retries from config, default to 2
            max_retries = prompts.get("maxRetries", 2)

            result.append(
                lex.CfnBot.SlotProperty(
                    name=slot_name,
                    slot_type_name=slot_type,
                    value_elicitation_setting=lex.CfnBot.SlotValueElicitationSettingProperty(
                        slot_constraint=slot_constraint,
                        prompt_specification=lex.CfnBot.PromptSpecificationProperty(
                            max_retries=max_retries,
                            message_groups_list=prompt_messages,
                        ),
                    ),
                )
            )
            print(f"[LexBotsStack]   Loaded slot: {slot_name} (type: {slot_type}, constraint: {slot_constraint})")

        return result

    def _load_slot_types(self, locale_path: str, bot_logical_id: str, locale_id: str) -> List[lex.CfnBot.SlotTypeProperty]:
        """Load custom slot types from the locale folder."""
        slot_types_path = os.path.join(locale_path, "SlotTypes")
        if not os.path.isdir(slot_types_path):
            return []

        result = []
        for slot_type_folder in os.listdir(slot_types_path):
            slot_type_path = os.path.join(slot_types_path, slot_type_folder)
            if not os.path.isdir(slot_type_path):
                continue

            slot_type_json = _load_json(os.path.join(slot_type_path, "SlotType.json"))
            if not slot_type_json:
                continue

            slot_type_name = slot_type_json.get("name", slot_type_folder)
            
            # Build slot type values
            slot_type_values = []
            for value in (slot_type_json.get("slotTypeValues") or []):
                sample_value = value.get("sampleValue", {})
                if "value" in sample_value:
                    slot_type_values.append(
                        lex.CfnBot.SlotTypeValueProperty(
                            sample_value=lex.CfnBot.SampleValueProperty(
                                value=sample_value["value"]
                            ),
                            synonyms=[
                                lex.CfnBot.SampleValueProperty(value=syn.get("value", syn))
                                for syn in (value.get("synonyms") or [])
                                if isinstance(syn, dict) and "value" in syn or isinstance(syn, str)
                            ] if value.get("synonyms") else None,
                        )
                    )

            if slot_type_values:
                # Read resolution strategy from JSON, default to ORIGINAL_VALUE if not present
                value_selection_setting_json = slot_type_json.get("valueSelectionSetting", {})
                resolution_strategy = value_selection_setting_json.get("resolutionStrategy", "ORIGINAL_VALUE")
                
                # Ensure the value is uppercase (CDK enum requires uppercase)
                # Convert common variations to proper enum values
                resolution_strategy_upper = resolution_strategy.upper()
                if resolution_strategy_upper not in ["ORIGINAL_VALUE", "TOP_RESOLUTION", "CONCATENATION"]:
                    # Default to ORIGINAL_VALUE if invalid value found
                    print(f"[LexBotsStack] Warning: Invalid resolutionStrategy '{resolution_strategy}' for slot type '{slot_type_name}', defaulting to ORIGINAL_VALUE")
                    resolution_strategy_upper = "ORIGINAL_VALUE"
                
                result.append(
                    lex.CfnBot.SlotTypeProperty(
                        name=slot_type_name,
                        slot_type_values=slot_type_values,
                        value_selection_setting=lex.CfnBot.SlotValueSelectionSettingProperty(
                            resolution_strategy=resolution_strategy_upper,
                        ),
                    )
                )

        return result

