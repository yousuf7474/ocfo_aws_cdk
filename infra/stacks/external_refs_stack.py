"""
External References Stack for Amazon Connect.

Provides references to externally-deployed resources:
1. Lex bots (deployed via deploy-lex-bots.ps1)
2. Connect artifacts bucket and audio prompts
3. Survey contact flow

Lex bots are discovered from resources/lexbots folder and their SSM parameters
are looked up or created as placeholders using resources/arn_ssm_mappings.json.

Uses CloudFormation Fn::Sub for deploy-time ARN resolution via SSM parameters.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

import aws_cdk as cdk
from aws_cdk import (
    Stack,
    Fn,
    aws_iam as iam,
    aws_ssm as ssm,
    aws_connect as connect,
    aws_s3 as s3,
    aws_s3_deployment as s3deploy,
    aws_kms as kms,
    custom_resources as cr,
)

try:
    import boto3
    from botocore.exceptions import ClientError
except ImportError:
    boto3 = None
    ClientError = None

try:
    from ..utils.resource_discovery import (
        discover_lexbots,
        load_arn_ssm_mappings,
        load_lex_code_hook_mappings,
        RESOURCES_DIR,
    )
    pass  # No SSM helpers needed - no boto3 calls during synth
except ImportError:
    from utils.resource_discovery import (  # type: ignore
        discover_lexbots,
        load_arn_ssm_mappings,
        load_lex_code_hook_mappings,
        RESOURCES_DIR,
    )
    pass  # No SSM helpers needed - no boto3 calls during synth

try:
    from config.domain_resources import get_domain_resources
except ImportError:
    from infra.config.domain_resources import get_domain_resources  # type: ignore

try:
    from ..config.lex_specs import get_lex_bot_specs_for_domain
except ImportError:
    try:
        from infra.config.lex_specs import get_lex_bot_specs_for_domain  # type: ignore
    except ImportError:
        from config.lex_specs import get_lex_bot_specs_for_domain  # type: ignore


def _normalize_connect_instance_id(raw_value: str) -> str:
    """Accept either a bare Connect instance ID or a full ARN and always return the ID."""
    value = (raw_value or "").strip()
    if value.startswith("arn:aws:connect:"):
        parts = value.split("/", 1)
        if len(parts) == 2 and parts[1]:
            return parts[1]
    return value


def _load_json_file(path: str) -> Dict[str, Any]:
    """Load a JSON file safely."""
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _build_lex_arn_to_ssm_map() -> Dict[str, str]:
    """
    Build a mapping from Lex bot alias ARNs to SSM parameter paths.
    Uses resources/arn_ssm_mappings.json as the source of truth.
    """
    arn_mappings = load_arn_ssm_mappings()
    lex_arn_to_ssm = {}
    
    for arn, ssm_path in arn_mappings.items():
        if "lex:" in arn.lower():
            lex_arn_to_ssm[arn] = ssm_path
    
    return lex_arn_to_ssm


def _get_lex_bot_ssm_from_mappings(
    bot_folder_name: str,
    instance_name: str,
    arn_mappings: Dict[str, str],
) -> Optional[str]:
    """
    Look up SSM parameter path for a Lex bot from arn_ssm_mappings.
    Returns the SSM path if found, None otherwise.
    """
    # Look for a matching SSM path in the mappings
    for arn, ssm_path in arn_mappings.items():
        if "lex:" not in arn.lower():
            continue
        # Check if the SSM path contains the bot folder name
        if bot_folder_name.lower() in ssm_path.lower():
            return ssm_path
        # Also check if the instance prefix matches
        if instance_name and f"/connect/{instance_name}/" in ssm_path.lower():
            if bot_folder_name.replace("-ocfo-test", "").lower() in ssm_path.lower():
                return ssm_path
    return None


def _discover_lex_bots_with_ssm() -> List[Dict[str, Any]]:
    """
    Discover all Lex bots from resources/lexbots and associate them with SSM paths
    from resources/arn_ssm_mappings.json.
    
    Returns a list of bot info dicts with:
    - bot_name: The bot name
    - folder_name: The folder name in resources/lexbots
    - alias_name: The alias name from deploy.json
    - bot_id: The bot identifier from Bot.json
    - ssm_path: The SSM parameter path (from arn_ssm_mappings or generated)
    - arn: The Lex bot alias ARN (if found in mappings)
    - bedrock_kb_arns: List of Bedrock KB ARNs used by the bot
    """
    arn_mappings = load_arn_ssm_mappings()
    code_hook_mappings = load_lex_code_hook_mappings()
    
    # Build reverse mapping: SSM path contains -> ARN
    ssm_to_arn = {ssm: arn for arn, ssm in arn_mappings.items() if "lex:" in arn.lower()}
    
    # Discover bots from resources/lexbots
    discovered = discover_lexbots()
    result = []
    
    for bot in discovered:
        # Read deploy.json for alias info
        deploy_json_path = os.path.join(RESOURCES_DIR, "lexbots", bot.folder_name, "deploy.json")
        deploy_config = _load_json_file(deploy_json_path)
        alias_name = deploy_config.get("aliasName", "dev")
        
        # Try to find matching ARN/SSM from mappings
        ssm_path = None
        matched_arn = None
        
        for arn, ssm in arn_mappings.items():
            if "lex:" not in arn.lower():
                continue
            # Check if SSM path contains the bot folder name
            if bot.folder_name.lower() in ssm.lower():
                ssm_path = ssm
                matched_arn = arn
                break
        
        # If not found, generate a default SSM path
        if not ssm_path:
            # Extract instance from folder name (e.g., "ocio-aws-test" from "OCIO-SD-FAQ-Bot-ocfo-test")
            safe_name = re.sub(r"[^a-zA-Z0-9-]", "-", bot.folder_name).lower()
            # Default to a generic path
            ssm_path = f"/connect/default/lex/{safe_name}/aliases/{alias_name}/arn"
        
        result.append({
            "bot_name": bot.name,
            "folder_name": bot.folder_name,
            "alias_name": alias_name,
            "bot_id": bot.folder_name,  # Will be overridden if Bot.json exists
            "ssm_path": ssm_path,
            "arn": matched_arn,
            "bedrock_kb_arns": list(bot.intents_with_bedrock_kb.values()) if bot.intents_with_bedrock_kb else [],
            "code_hooks": list(bot.intents_with_code_hooks.values()) if bot.intents_with_code_hooks else [],
        })
    
    return result


class ExternalRefsStack(Stack):
    """
    Stack that provides references to resources deployed by other stacks.
    
    Lex bots are deployed via LexBotsStack CDK stack. This stack receives
    Lex bot SSM parameters from LexBotsStack and provides them to other stacks.
    If LexBotsStack is not used, this stack can discover bots and lookup/create
    SSM placeholders as a fallback.
    
    Also creates:
    - Connect artifacts bucket for audio prompts
    - Audio prompt deployment
    - Survey contact flow
    """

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
        lex_bot_params: Dict[str, ssm.StringParameter] | None = None,
        lex_ssm_by_bot: Dict[str, str] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self._project = project
        self._environment_name = environment_name
        self._arn_ssm_mappings = load_arn_ssm_mappings()

        domain_resources = get_domain_resources(domain)
        if domain_resources.slug != domain:
            raise ValueError(
                f"ExternalRefsStack received mismatched domain '{domain}'."
            )
        self._domain_resources = domain_resources

        # Look up Connect Instance ARN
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

        # =====================================================================
        # Lex Bot SSM Parameters
        # Use params from LexBotsStack if provided, otherwise discover/lookup
        # =====================================================================
        self.lex_alias_params: Dict[str, ssm.IStringParameter] = {}
        self.lex_ssm_by_bot: Dict[str, str] = {}  # bot_folder_name -> ssm_path
        allowed_alias_keys = None if lex_alias_whitelist is None else set(lex_alias_whitelist)

        # If Lex bots were deployed via LexBotsStack, use those params
        if lex_bot_params and lex_ssm_by_bot:
            print(f"[ExternalRefsStack] Using {len(lex_bot_params)} Lex bot params from LexBotsStack")
            for folder_name, param in lex_bot_params.items():
                safe_key = re.sub(r"[^a-zA-Z0-9_]", "_", folder_name).lower()
                self.lex_alias_params[safe_key] = param
                if folder_name in lex_ssm_by_bot:
                    self.lex_ssm_by_bot[folder_name] = lex_ssm_by_bot[folder_name]
        else:
            # Fallback: Discover bots and lookup/create SSM params
            print("[ExternalRefsStack] No LexBotsStack params provided, using discovery/lookup")
            
            # Load lex code hook mappings for additional bot info
            code_hook_mappings = load_lex_code_hook_mappings()
            bots_from_mappings = code_hook_mappings.get("bots", {})
            
            # Discover Lex bots with their SSM mappings
            discovered_bots = _discover_lex_bots_with_ssm()
            print(f"[ExternalRefsStack] Discovered {len(discovered_bots)} Lex bots from resources/lexbots")

            for bot_info in discovered_bots:
                folder_name = bot_info["folder_name"]
                alias_name = bot_info["alias_name"]
                
                ssm_path = None
                matched_arn = None
                
                # First check if this bot is already handled by LexBotsStack
                if lex_ssm_by_bot and folder_name in lex_ssm_by_bot:
                    ssm_path = lex_ssm_by_bot[folder_name]
                    self.lex_ssm_by_bot[folder_name] = ssm_path
                    safe_key = re.sub(r"[^a-zA-Z0-9_]", "_", folder_name).lower()
                    # Reference the param from LexBotsStack
                    if lex_bot_params and folder_name in lex_bot_params:
                        self.lex_alias_params[safe_key] = lex_bot_params[folder_name]
                    print(f"[ExternalRefsStack] Using LexBotsStack SSM for {folder_name}: {ssm_path}")
                    continue
                
                # Check arn_ssm_mappings for this bot
                for arn, ssm_param in self._arn_ssm_mappings.items():
                    if "lex:" not in arn.lower():
                        continue
                    if folder_name.lower() in ssm_param.lower():
                        ssm_path = ssm_param
                        matched_arn = arn
                        break
                
                # Fallback: use target format (project/environment)
                if not ssm_path:
                    safe_folder_name = re.sub(r"[^a-zA-Z0-9-]", "-", folder_name).lower()
                    ssm_path = f"/connect/{project}/{environment_name}/lex/{safe_folder_name}/aliases/{alias_name}/arn"
                
                self.lex_ssm_by_bot[folder_name] = ssm_path
                # Just store the SSM path - no boto3 lookups during synth
                # The actual SSM params will be created by LexBotsStack or deploy-lex-bots.ps1
                print(f"[ExternalRefsStack] Lex bot {folder_name} -> {ssm_path}")
        
        # Also process domain-specific Lex bot specs for backward compatibility
        # Just store the SSM paths - no boto3 lookups during synth
        try:
            domain_bot_specs = get_lex_bot_specs_for_domain(domain)
            for bot_spec in domain_bot_specs:
                alias_specs = (
                    bot_spec.alias_specs
                    if allowed_alias_keys is None
                    else tuple(alias for alias in bot_spec.alias_specs if alias.key in allowed_alias_keys)
                )
                
                for alias_spec in alias_specs:
                    param_name = alias_spec.param_suffix.lstrip("/")
                    ssm_param_path = f"/connect/{project}/{environment_name}/{param_name}"
                    
                    # Skip if already processed
                    if alias_spec.key in self.lex_alias_params:
                        continue
                    
                    # Store the path for reference - SSM params created by other stacks
                    self.lex_ssm_by_bot[f"domain_{alias_spec.key}"] = ssm_param_path
        except Exception as e:
            print(f"[ExternalRefsStack] Warning: Could not load domain bot specs: {e}")

        # Legacy attribute accessors for compatibility
        self.lex_oft_menu_alias_param = self.lex_alias_params.get("lex_oft_menu_alias")
        self.lex_ccu_faq_alias_param = self.lex_alias_params.get("lex_ccu_faq_alias")
        self.lex_ccu_main_menu_param = self.lex_alias_params.get("lex_ccu_main_menu")
        self.lex_ccu_main_menu_es_param = self.lex_alias_params.get("lex_ccu_main_menu_es")
        self.lex_sd_main_menu_param = self.lex_alias_params.get("lex_sd_main_menu")
        
        # Map common bot names to their SSM params for flow usage
        self._create_lex_param_aliases()

        # =====================================================================
        # Artifacts Bucket for Connect assets (audio prompts, etc.)
        # =====================================================================
        artifacts_bucket_name = f"{project}-{environment_name}-connect-artifacts-{self.account}-{self.region}".lower()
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

        # Publish bucket name to SSM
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
                },
                physical_resource_id=cr.PhysicalResourceId.of(artifacts_bucket_param_name),
            ),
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

        # =====================================================================
        # Deploy audio files to S3
        # =====================================================================
        audio_asset_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "assets", "audio")
        
        if os.path.isdir(audio_asset_path):
            if use_kms:
                prompt_deployment = s3deploy.BucketDeployment(
                    self,
                    "DeployPrompt",
                    destination_bucket=artifacts_bucket,
                    destination_key_prefix="prompts",
                    sources=[s3deploy.Source.asset(audio_asset_path)],
                    server_side_encryption=s3deploy.ServerSideEncryption.AWS_KMS,
                    server_side_encryption_aws_kms_key_id=s3_kms_key_arn,
                    memory_limit=512,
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

            try:
                prompt_cfn = prompt_deployment.node.default_child
                if isinstance(prompt_cfn, cdk.CfnResource):
                    prompt_cfn.cfn_options.deletion_policy = cdk.CfnDeletionPolicy.RETAIN
                    prompt_cfn.add_override("UpdateReplacePolicy", "Retain")
            except Exception:
                pass

            if use_kms:
                kms_key_for_deploy = kms.Key.from_key_arn(self, "ArtifactsBucketKmsKeyForDeploy", s3_kms_key_arn)
                kms_key_for_deploy.grant_encrypt_decrypt(prompt_deployment.handler_role)

            audio_file_name = "ShortMusic.wav"

            prompt = connect.CfnPrompt(
                self,
                "ShortMusicPrompt",
                instance_arn=instance_arn,
                name="ShortMusicPrompt",
                description="Short music prompt",
                s3_uri=f"s3://{artifacts_bucket_name}/prompts/{audio_file_name}",
            )
            prompt.node.add_dependency(prompt_deployment)
            
            self.prompt_shortmusic_param = ssm.StringParameter(
                self,
                "PromptShortMusicParam",
                parameter_name=f"/connect/{project}/{environment_name}/prompt/shortmusic/arn",
                string_value=prompt.attr_prompt_arn,
                description="ShortMusic prompt ARN",
            )
        else:
            # Create placeholder prompt param if no audio assets
            self.prompt_shortmusic_param = ssm.StringParameter(
                self,
                "PromptShortMusicPlaceholderParam",
                parameter_name=f"/connect/{project}/{environment_name}/prompt/shortmusic/arn",
                string_value="PLACEHOLDER",
                description="ShortMusic prompt ARN (placeholder)",
            )

        # =====================================================================
        # Survey contact flow
        # =====================================================================
        # SSM placeholder counter for unique variable names
        ssm_var_counter: List[int] = [0]
        ssm_replacements: Dict[str, str] = {}
        
        if survey_template:
            # Get content from template
            if "content" in survey_template and isinstance(survey_template["content"], dict):
                content_obj = survey_template["content"]
            elif "content" in survey_template and isinstance(survey_template["content"], str):
                content_obj = survey_template["content"]
            else:
                content_obj = survey_template
            
            # Replace ARNs with ${VarN} placeholders for deploy-time resolution
            def _collect_arns(obj: Any) -> Any:
                if isinstance(obj, str):
                    if obj in self._arn_ssm_mappings:
                        var_name = f"SsmArn{ssm_var_counter[0]}"
                        ssm_var_counter[0] += 1
                        ssm_replacements[var_name] = self._arn_ssm_mappings[obj]
                        return f"${{{var_name}}}"
                    return obj
                if isinstance(obj, dict):
                    return {k: _collect_arns(v) for k, v in obj.items()}
                if isinstance(obj, list):
                    return [_collect_arns(v) for v in obj]
                return obj
            
            if isinstance(content_obj, dict):
                processed = _collect_arns(content_obj)
                survey_content_json = json.dumps(processed)
            else:
                survey_content_json = str(content_obj)
        else:
            survey_content_json = json.dumps({
                "Version": "2019-10-30",
                "StartAction": "a",
                "Actions": [
                    {
                        "Identifier": "a",
                        "Type": "MessageParticipant",
                        "Parameters": {"Text": "Please rate your experience."},
                        "Transitions": {"NextAction": "b", "Errors": [{"NextAction": "b", "ErrorType": "NoMatchingError"}]}
                    },
                    {"Identifier": "b", "Type": "DisconnectParticipant", "Parameters": {}, "Transitions": {}}
                ]
            })

        # If we have SSM replacements, use Fn.sub() for deploy-time resolution
        if ssm_replacements:
            sub_map: Dict[str, str] = {}
            for var_name, ssm_path in ssm_replacements.items():
                sub_map[var_name] = f"{{{{resolve:ssm:{ssm_path}}}}}"
            survey_content = Fn.sub(survey_content_json, sub_map)
            print(f"[ExternalRefsStack] Survey flow: Using Fn.sub with {len(ssm_replacements)} SSM replacements")
        else:
            survey_content = survey_content_json

        # Use project-prefixed name to avoid conflicts with existing resources
        survey_flow_name = f"{project}-Survey-Flow"
        survey_flow = connect.CfnContactFlow(
            self,
            "SurveyFlow",
            instance_arn=instance_arn,
            name=survey_flow_name,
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
            description="Survey flow ARN",
        )

    def _create_lex_param_aliases(self) -> None:
        """Create common aliases for Lex params used in flows."""
        # Map common flow attribute names to discovered bot SSM params
        alias_mappings = {
            # OCIO/SD bots
            "SDMainMenuBot": ["ocio_servicedesk_menuselection_ocfo_test", "ocio_sd_menuselection"],
            "SD-OtherHelpBot": ["ocio_sd_otherhelp_bot_ocfo_test", "ocio_sd_otherhelp"],
            "SD-FAQ-Bot": ["ocio_sd_faq_bot_ocfo_test", "ocio_sd_faq"],
            "SD-CallbackBot": ["ocio_sd_callback_bot_ocfo_test", "ocio_sd_callback"],
            "SD-TicketStatusBot": ["ocio_sd_ticketnumberstatus_bot_ocfo_test", "ocio_sd_ticketstatus"],
            "SD-SMSBot": ["ocio_sd_sendsms_bot_ocfo_test", "ocio_sd_sms"],
            # OFT/CCU bots
            "CCU-MenuBot": ["oft_ccu_menuselection_ocfo_test", "oft_ccu_menu"],
            "CCU-FAQBot": ["oft_ccu_faq_bot_ocfo_test", "oft_ccu_faq"],
            "CCU-LanguageBot": ["oft_ccu_language_selection_ocfo_test", "oft_ccu_language"],
            "CCU-ReferenceBot": ["oft_ccu_getreferencenumber_ocfo_test", "oft_ccu_reference"],
            # OFT/UProperty bots
            "UProperty-MenuBot": ["oft_uproperty_mainmenu_ocfo_test", "oft_uproperty_menu"],
            "UProperty-LetterBot": ["oft_uproperty_getletterid_ocfo_test", "oft_uproperty_letter"],
            # DIFS bots
            "DIFS-MenuBot": ["difs_menu_selection_ocfo_test", "difs_menu"],
            "DIFS-FAQBot": ["difs_faq_bot_ocfo_test", "difs_faq"],
        }
        
        for flow_attr, possible_keys in alias_mappings.items():
            for key in possible_keys:
                if key in self.lex_alias_params:
                    self.lex_alias_params[flow_attr] = self.lex_alias_params[key]
                    break

    def get_lex_ssm_path(self, bot_folder_name: str) -> Optional[str]:
        """Get the SSM parameter path for a Lex bot by folder name."""
        return self.lex_ssm_by_bot.get(bot_folder_name)
    
    def get_lex_param(self, key: str) -> Optional[ssm.IStringParameter]:
        """Get a Lex SSM parameter by key."""
        return self.lex_alias_params.get(key)
