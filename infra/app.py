import os

import aws_cdk as cdk
from aws_cdk import Environment

from stacks.pipeline_stack import PipelineStack


app = cdk.App()

# Require critical environment variables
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

# Environment configuration (no hardcoded defaults)
account = os.getenv("CDK_DEFAULT_ACCOUNT") or require_env("AWS_ACCOUNT_ID")
region = os.getenv("CDK_DEFAULT_REGION") or require_env("AWS_REGION")
env = Environment(account=account, region=region)

project = os.getenv("PROJECT") or app.node.try_get_context("project")
environment_name = os.getenv("ENVIRONMENT") or app.node.try_get_context("environment")
if not project:
    raise ValueError("Required environment variable 'PROJECT' is not set.")
if not environment_name:
    raise ValueError("Required environment variable 'ENVIRONMENT' is not set.")

# USE_KMS flag: default to True to preserve current behavior if unset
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

# KMS key ARNs are only required when USE_KMS=true
s3_kms_key_arn = ""
default_kms_key_arn = ""
if use_kms:
    s3_kms_key_arn = require_env("S3_KMS_KEY_ARN")
    default_kms_key_arn = require_env("DEFAULT_KMS_KEY_ARN")

# Only deploy the pipeline; the pipeline deploys all service stacks via DeployStage
PipelineStack(
    app,
    f"{project}-{environment_name}-pipeline",
    env=env,
    project=project,
    environment_name=environment_name,
    code_connection_arn=require_env("CODESTAR_CONNECTION_ARN"),
    repository_full_name=require_env("REPOSITORY_FULL_NAME"),
    branch_name=require_env("REPOSITORY_BRANCH"),
    use_kms=use_kms,
    retain_connect_instance=retain_connect_instance,
    # KMS key ARNs (only used when use_kms=True)
    s3_kms_key_arn=s3_kms_key_arn,
    default_kms_key_arn=default_kms_key_arn,
)

app.synth()


