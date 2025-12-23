from aws_cdk import (
    Stack,
    aws_iam as iam,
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
from typing import Any, Dict, Iterable, Optional

try:
    import boto3
    from botocore.exceptions import ClientError
except ImportError:
    boto3 = None
    ClientError = None

try:
    from config.domain_resources import get_domain_resources
except ImportError:  # pragma: no cover - fallback when importing via package
    from infra.config.domain_resources import get_domain_resources  # type: ignore

try:
    from ..config.lex_specs import get_lex_bot_specs_for_domain
except ImportError:
    try:
        from infra.config.lex_specs import get_lex_bot_specs_for_domain  # type: ignore
    except ImportError:
        from config.lex_specs import get_lex_bot_specs_for_domain  # type: ignore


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


class ExternalRefsStack(Stack):
    """
    Stack that provides references to externally-deployed resources.
    
    Lex bots are deployed separately via deploy-lex-bots.ps1 script.
    This stack looks up the SSM parameters published by that script
    and provides them to other stacks that need Lex alias ARNs.
    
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
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        domain_resources = get_domain_resources(domain)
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

        # =====================================================================
        # Lex Alias Parameters - Look up from SSM (deployed by deploy-lex-bots.ps1)
        # Note: Parameters are optional - if they don't exist, they're skipped
        # =====================================================================
        self.lex_alias_params: Dict[str, ssm.IStringParameter] = {}

        allowed_alias_keys = None if lex_alias_whitelist is None else set(lex_alias_whitelist)

        # Get domain-specific Lex bot specs to know which SSM params to look up
        domain_bot_specs = get_lex_bot_specs_for_domain(domain)

        # Helper function to check if SSM parameter exists
        def _ssm_parameter_exists(param_path: str) -> bool:
            """Check if an SSM parameter exists at synthesis time."""
            if not boto3:
                # If boto3 is not available, assume parameter exists (will fail at deploy time if not)
                return True
            try:
                ssm_client = boto3.client("ssm", region_name=self.region)
                ssm_client.get_parameter(Name=param_path)
                return True
            except ClientError as e:
                if e.response["Error"]["Code"] == "ParameterNotFound":
                    return False
                # For other errors, assume it exists (will fail at deploy time if not)
                return True
            except Exception:
                # If we can't check (e.g., no credentials), assume it exists
                return True

        for bot_spec in domain_bot_specs:
            alias_specs = (
                bot_spec.alias_specs
                if allowed_alias_keys is None
                else tuple(alias for alias in bot_spec.alias_specs if alias.key in allowed_alias_keys)
            )
            for alias_spec in alias_specs:
                # SSM parameter path matches what deploy-lex-bots.ps1 creates
                param_name = alias_spec.param_suffix.lstrip("/")
                ssm_param_path = f"/connect/{project}/{environment_name}/{param_name}"
                
                # Check if parameter exists before trying to reference it
                if not _ssm_parameter_exists(ssm_param_path):
                    print(f"Warning: Lex alias parameter '{ssm_param_path}' not found. Skipping. "
                          f"Deploy Lex bots first or create the parameter manually.")
                    continue
                
                # Look up existing SSM parameter (created by deploy-lex-bots.ps1)
                param = ssm.StringParameter.from_string_parameter_name(
                    self,
                    f"{bot_spec.logical_name}{alias_spec.key.replace('_', '').title()}LookupParam",
                    string_parameter_name=ssm_param_path,
                )
                self.lex_alias_params[alias_spec.key] = param

        # Provide alternative keys for compatibility
        if "lex_sd_main_menu" in self.lex_alias_params and "lex_sd_vip_alias" not in self.lex_alias_params:
            self.lex_alias_params["lex_sd_vip_alias"] = self.lex_alias_params["lex_sd_main_menu"]

        # Legacy attribute accessors for compatibility
        self.lex_oft_menu_alias_param = self.lex_alias_params.get("lex_oft_menu_alias")
        self.lex_ccu_faq_alias_param = self.lex_alias_params.get("lex_ccu_faq_alias")
        self.lex_ccu_main_menu_param = self.lex_alias_params.get("lex_ccu_main_menu")
        self.lex_ccu_main_menu_es_param = self.lex_alias_params.get("lex_ccu_main_menu_es")
        self.lex_sd_main_menu_param = self.lex_alias_params.get("lex_sd_main_menu")

        # =====================================================================
        # Artifacts Bucket for Connect assets (audio prompts, etc.)
        # =====================================================================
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

        # =====================================================================
        # Deploy audio files to S3
        # =====================================================================
        audio_asset_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "assets", "audio")
        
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

        # Ensure the custom resource is RETAINed to avoid hangs with BucketDeployment
        try:
            prompt_cfn = prompt_deployment.node.default_child
            if isinstance(prompt_cfn, cdk.CfnResource):
                prompt_cfn.cfn_options.deletion_policy = cdk.CfnDeletionPolicy.RETAIN
                prompt_cfn.add_override("UpdateReplacePolicy", "Retain")
        except Exception:
            pass

        # Grant the deployment Lambda permission to use the KMS key for uploads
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
        )

        # =====================================================================
        # Survey contact flow
        # =====================================================================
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
