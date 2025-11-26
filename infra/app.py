import os
import re

import aws_cdk as cdk
from aws_cdk import Environment

from config.project_profiles import PROJECT_PROFILES, require_profile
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


def _coerce_project_list(raw_value: object) -> list[str]:
    if raw_value is None:
        return []
    if isinstance(raw_value, str):
        tokens = []
        for part in raw_value.split(","):
            token = part.strip()
            if not token:
                continue
            tokens.append(token)
        return tokens
    if isinstance(raw_value, (list, tuple)):
        return [str(item).strip() for item in raw_value if str(item).strip()]
    return [str(raw_value).strip()]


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

projects_setting = os.getenv("PROJECTS")
if not projects_setting:
    projects_setting = app.node.try_get_context("projects")

target_projects = _coerce_project_list(projects_setting)
if not target_projects:
    target_projects = sorted(PROJECT_PROFILES.keys())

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
enable_wisdom_data_integration = _parse_bool(
    os.getenv("ENABLE_WISDOM_DATA_INTEGRATION", None)
    if os.getenv("ENABLE_WISDOM_DATA_INTEGRATION", None) is not None
    else app.node.try_get_context("enable_wisdom_data_integration"),
    default=False,
)
_wisdom_data_source_uri_ctx = app.node.try_get_context("wisdom_data_source_uri")
wisdom_data_source_uri = os.getenv("WISDOM_DATA_SOURCE_URI") or (
    str(_wisdom_data_source_uri_ctx) if _wisdom_data_source_uri_ctx is not None else ""
)
wisdom_data_source_uri = wisdom_data_source_uri.strip()

s3_kms_key_arn = ""
default_kms_key_arn = ""
if use_kms:
    s3_kms_key_arn = require_env("S3_KMS_KEY_ARN")
    default_kms_key_arn = require_env("DEFAULT_KMS_KEY_ARN")

for project_name in target_projects:
    profile = require_profile(project_name)
    stack_project_id = _safe_stack_component(project_name)
    stack_name_prefix = f"{stack_project_id}-{environment_name}"
    PipelineStack(
        app,
        f"{stack_name_prefix}-pipeline",
        env=env,
        project=project_name,
        environment_name=environment_name,
        project_profile=profile,
        stack_name_prefix=stack_name_prefix,
        code_connection_arn=require_env("CODESTAR_CONNECTION_ARN"),
        repository_full_name=require_env("REPOSITORY_FULL_NAME"),
        branch_name=require_env("REPOSITORY_BRANCH"),
        use_kms=use_kms,
        retain_connect_instance=retain_connect_instance,
        s3_kms_key_arn=s3_kms_key_arn,
        default_kms_key_arn=default_kms_key_arn,
        enable_wisdom_data_integration=enable_wisdom_data_integration,
        wisdom_data_source_uri=wisdom_data_source_uri,
    )

app.synth()
