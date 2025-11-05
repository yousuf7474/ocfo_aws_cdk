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

# Helper: read from env first, then CDK context
def require_setting(env_name: str, *context_keys: str) -> str:
    """Return a required setting from environment or CDK context.

    Looks up the provided environment variable name first; if not found, tries
    each of the supplied context keys (passed with -c or defined in cdk.json).
    """
    value = os.getenv(env_name)
    if not value:
        for key in context_keys:
            ctx_val = app.node.try_get_context(key)
            if ctx_val:
                value = ctx_val
                break
    if not value:
        keys_list = ", ".join((env_name,) + context_keys) if context_keys else env_name
        raise ValueError(
            f"Required setting not provided. Supply env '{env_name}' or context key(s): {keys_list}."
        )
    return value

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

# Only deploy the pipeline; the pipeline deploys all service stacks via DeployStage
PipelineStack(
    app,
    f"{project}-{environment_name}-pipeline",
    env=env,
    project=project,
    environment_name=environment_name,
    code_connection_arn=require_setting(
        "CODESTAR_CONNECTION_ARN",
        "codestar_connection_arn",
        "code_connection_arn",
        "CodeStarConnectionArn",
    ),
    repository_full_name=(
        os.getenv("REPOSITORY_FULL_NAME")
        or app.node.try_get_context("repository_full_name")
        or app.node.try_get_context("repository")
        or "yousuf7474/connect-project-cdk"
    ),
    branch_name=(
        os.getenv("REPOSITORY_BRANCH")
        or app.node.try_get_context("repository_branch")
        or app.node.try_get_context("branch")
        or "main"
    ),
    # KMS key ARNs (required)
    s3_kms_key_arn=require_env("S3_KMS_KEY_ARN"),
    default_kms_key_arn=require_env("DEFAULT_KMS_KEY_ARN"),
)

app.synth()


