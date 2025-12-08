import os
import re

import aws_cdk as cdk
from aws_cdk import Environment

try:
    from config.project_profiles import require_profile
except ImportError:  # pragma: no cover - fallback when running via package import
    from infra.config.project_profiles import require_profile  # type: ignore
from stacks.pipeline_stack import PipelineStack


app = cdk.App()


def require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Required environment variable '{name}' is not set.")
    return value


def _parse_bool(value: str | bool | None, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    v = str(value).strip().lower()
    if v in ("1", "true", "yes", "y", "on"):
        return True
    if v in ("0", "false", "no", "n", "off"):
        return False
    return default


def _safe_stack_component(value: str) -> str:
    sanitized = re.sub(r"[^A-Za-z0-9-]", "-", value or "")
    sanitized = re.sub(r"-{2,}", "-", sanitized).strip("-")
    if not sanitized:
        sanitized = "stack"
    if not sanitized[0].isalpha():
        sanitized = f"a{sanitized}"
    return sanitized


account = os.getenv("CDK_DEFAULT_ACCOUNT") or require_env("AWS_ACCOUNT_ID")
region = os.getenv("CDK_DEFAULT_REGION") or require_env("AWS_REGION")
env = Environment(account=account, region=region)

environment_name = os.getenv("ENVIRONMENT") or app.node.try_get_context("environment")
if not environment_name:
    raise ValueError("Required environment variable 'ENVIRONMENT' is not set.")

use_kms = _parse_bool(
    os.getenv("USE_KMS", None) if os.getenv("USE_KMS", None) is not None else app.node.try_get_context("use_kms"),
    default=True,
)
retain_connect_instance = _parse_bool(
    os.getenv("RETAIN_CONNECT_INSTANCE", None)
    if os.getenv("RETAIN_CONNECT_INSTANCE", None) is not None
    else app.node.try_get_context("retain_connect_instance"),
    default=False,
)

# Define the 4 Connect instances to deploy (test environment)
connect_instances = [
    "otr-aws-test",
    "ofos-aws-test",
    "oft-aws-test",
    "ocio-aws-test",
]

# Check if we should deploy pipelines or just core stacks
deploy_pipelines = _parse_bool(
    os.getenv("DEPLOY_PIPELINES", None) if os.getenv("DEPLOY_PIPELINES", None) is not None else app.node.try_get_context("deploy_pipelines"),
    default=False,  # Default to deploying core stacks directly
)

# Deploy core stacks or pipelines for each instance with instance-specific KMS keys
for instance_name in connect_instances:
    # Get instance-specific KMS keys from environment variables
    # Format: {INSTANCE}_S3_KMS_KEY_ARN and {INSTANCE}_DEFAULT_KMS_KEY_ARN
    instance_env_var_prefix = instance_name.replace("-", "_").upper()
    s3_kms_key_arn_env = f"{instance_env_var_prefix}_S3_KMS_KEY_ARN"
    default_kms_key_arn_env = f"{instance_env_var_prefix}_DEFAULT_KMS_KEY_ARN"
    
    s3_kms_key_arn = require_env(s3_kms_key_arn_env) if use_kms else ""
    default_kms_key_arn = require_env(default_kms_key_arn_env) if use_kms else ""
    
    # Extract base project name (remove environment suffix if present)
    # Instance names like "otr-aws-dev" should become project "otr-aws" with env "dev"
    base_project_name = instance_name
    if instance_name.endswith(f"-{environment_name}"):
        base_project_name = instance_name[:-len(f"-{environment_name}")]
    
    # Use base_project_name for stack_project_id to avoid duplicate environment suffix
    stack_project_id = _safe_stack_component(base_project_name)
    # Base prefix used for logical IDs and resource-friendly names
    # Always include environment_name to ensure unique stack names across environments
    stack_prefix = f"{stack_project_id}-{environment_name}"
    # Stack names should carry the connect-resources suffix; resources should not
    stack_name_prefix = f"{stack_prefix}-connect-resources"
    
    domain_slug = instance_name.split("-", 1)[0]
    profile_key = f"{domain_slug}.aws"
    project_profile = require_profile(profile_key)

    PipelineStack(
        app,
        f"{stack_name_prefix}-pipeline",
        stack_name=f"{stack_name_prefix}-pipeline",
        env=env,
        project=base_project_name,
        environment_name=environment_name,
        project_profile=project_profile,
        stack_prefix=stack_prefix,
        domain=domain_slug,
        code_connection_arn=require_env("CODESTAR_CONNECTION_ARN"),
        repository_full_name=require_env("REPOSITORY_FULL_NAME"),
        branch_name=require_env("REPOSITORY_BRANCH"),
        use_kms=use_kms,
        retain_connect_instance=retain_connect_instance,
        s3_kms_key_arn=s3_kms_key_arn,
        default_kms_key_arn=default_kms_key_arn,
    )

app.synth()
