import os
import re

import aws_cdk as cdk
from aws_cdk import Environment

from stacks.core_stack import CoreStack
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
deploy_pipelines = _parse_bool(
    os.getenv("DEPLOY_PIPELINES", None)
    if os.getenv("DEPLOY_PIPELINES", None) is not None
    else app.node.try_get_context("deploy_pipelines"),
    default=True,
)

# Define the Connect projects to deploy; instance alias will be {project}-{environment_name}
projects = [
    "otr-aws",
    "ofos-aws",
    "oft-aws",
    "ocio-aws",
]

for project in projects:
    instance_name = f"{project}-{environment_name}"
    instance_env_var_prefix = instance_name.replace("-", "_").upper()
    s3_kms_key_arn_env = f"{instance_env_var_prefix}_S3_KMS_KEY_ARN"
    default_kms_key_arn_env = f"{instance_env_var_prefix}_DEFAULT_KMS_KEY_ARN"

    s3_kms_key_arn = require_env(s3_kms_key_arn_env) if use_kms else ""
    default_kms_key_arn = require_env(default_kms_key_arn_env) if use_kms else ""

    stack_name_prefix = _safe_stack_component(instance_name)

    if deploy_pipelines:
        PipelineStack(
            app,
            f"{stack_name_prefix}-pipeline",
            env=env,
            project=project,
            environment_name=environment_name,
            stack_name_prefix=stack_name_prefix,
            code_connection_arn=require_env("CODESTAR_CONNECTION_ARN"),
            repository_full_name=require_env("REPOSITORY_FULL_NAME"),
            branch_name=require_env("REPOSITORY_BRANCH"),
            use_kms=use_kms,
            retain_connect_instance=retain_connect_instance,
            s3_kms_key_arn=s3_kms_key_arn,
            default_kms_key_arn=default_kms_key_arn,
        )
    else:
        CoreStack(
            app,
            f"{stack_name_prefix}-core",
            stack_name=f"{stack_name_prefix}-core",
            env=env,
            project=project,
            environment_name=environment_name,
            use_kms=use_kms,
            retain_connect_instance=retain_connect_instance,
            s3_kms_key_arn=s3_kms_key_arn,
            default_kms_key_arn=default_kms_key_arn,
        )

app.synth()
