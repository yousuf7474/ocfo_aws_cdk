"""SSM helper utilities for placeholder management and resource lookup."""
from __future__ import annotations

import os
from typing import Any, Dict, Optional

try:
    import boto3
    from botocore.exceptions import ClientError
except ImportError:
    boto3 = None
    ClientError = None

# Cache for SSM parameters to avoid repeated API calls during CDK synthesis
_SSM_CACHE: Dict[str, Optional[str]] = {}
_SSM_CLIENT = None


def _get_ssm_client():
    """Get or create a cached SSM client."""
    global _SSM_CLIENT
    if _SSM_CLIENT is None:
        if boto3 is None:
            print("[SSM] Warning: boto3 not available - SSM placeholder creation disabled")
            return None
        region = os.getenv("AWS_REGION") or os.getenv("CDK_DEFAULT_REGION") or "us-east-1"
        profile = os.getenv("AWS_PROFILE")
        
        session_kwargs = {"region_name": region}  # Always set region
        if profile:
            session_kwargs["profile_name"] = profile
        
        try:
            session = boto3.Session(**session_kwargs)
            _SSM_CLIENT = session.client("ssm")
            print(f"[SSM] Initialized SSM client in region: {region}")
        except Exception as e:
            print(f"[SSM] Warning: Failed to create SSM client: {e}")
            return None
    return _SSM_CLIENT


def get_ssm_parameter(param_name: str) -> Optional[str]:
    """Fetch a parameter value from SSM Parameter Store (with caching)."""
    if param_name in _SSM_CACHE:
        return _SSM_CACHE[param_name]
    
    ssm = _get_ssm_client()
    if ssm is None:
        return None
    
    try:
        response = ssm.get_parameter(Name=param_name, WithDecryption=True)
        value = response["Parameter"]["Value"]
        _SSM_CACHE[param_name] = value
        return value
    except Exception as e:
        if ClientError and isinstance(e, ClientError):
            if e.response["Error"]["Code"] == "ParameterNotFound":
                _SSM_CACHE[param_name] = None
                return None
        _SSM_CACHE[param_name] = None
        return None


def ssm_parameter_exists(param_name: str) -> bool:
    """Check if an SSM parameter exists."""
    return get_ssm_parameter(param_name) is not None


def put_ssm_parameter(param_name: str, value: str, description: str = "") -> bool:
    """Create or update an SSM parameter. Returns True on success."""
    ssm = _get_ssm_client()
    if ssm is None:
        print(f"[SSM] Warning: No SSM client available (boto3 not configured) - cannot create {param_name}")
        return False
    
    try:
        ssm.put_parameter(
            Name=param_name,
            Value=value,
            Type="String",
            Overwrite=True,
            Description=description,
        )
        _SSM_CACHE[param_name] = value
        return True
    except Exception as e:
        print(f"[SSM] Warning: Failed to put parameter {param_name}: {e}")
        return False


def ensure_ssm_placeholder(
    param_name: str,
    placeholder_value: str = "PLACEHOLDER",
    description: str = "",
    raise_on_failure: bool = False
) -> str:
    """
    Ensure an SSM parameter exists. If it doesn't exist, create a placeholder.
    Returns the current value (either existing or placeholder).
    
    Args:
        param_name: SSM parameter name (e.g., /connect/project/env/flow/name/arn)
        placeholder_value: Value to use if parameter doesn't exist
        description: Description for the parameter
        raise_on_failure: If True, raise exception when placeholder creation fails
    
    Returns:
        The current parameter value (existing or placeholder)
    """
    existing = get_ssm_parameter(param_name)
    if existing:
        return existing
    
    # Create placeholder
    success = put_ssm_parameter(param_name, placeholder_value, description or f"Placeholder for {param_name}")
    if success:
        print(f"[SSM] Created placeholder: {param_name}")
    else:
        msg = f"[SSM] Failed to create placeholder for {param_name} - this may cause CloudFormation errors"
        print(msg)
        if raise_on_failure:
            raise RuntimeError(msg)
    return placeholder_value


def get_or_env(param_name: str, env_var_name: str) -> Optional[str]:
    """Get SSM parameter or fall back to environment variable."""
    value = get_ssm_parameter(param_name)
    if value:
        return value
    return os.getenv(env_var_name)


def as_ssm_dynamic_ref(param_name: str) -> str:
    """Return an SSM dynamic reference string for CloudFormation."""
    return f"{{{{resolve:ssm:{param_name}}}}}"


def get_connect_instance_params(project: str, environment_name: str) -> tuple[Optional[str], Optional[str]]:
    """
    Fetch Connect instance ID and ARN from SSM parameters, with fallback to env vars.
    Returns (instance_id, instance_arn).
    """
    id_param = f"/connect/{project}/{environment_name}/instance/id"
    arn_param = f"/connect/{project}/{environment_name}/instance/arn"
    
    instance_id = get_ssm_parameter(id_param)
    instance_arn = get_ssm_parameter(arn_param)
    
    # Fallback to environment variables
    if not instance_id or not instance_arn:
        instance_identifier = f"{project}-{environment_name}".replace("-", "_").upper()
        env_id = os.getenv(f"{instance_identifier}_CONNECT_INSTANCE_ID")
        env_arn = os.getenv(f"{instance_identifier}_CONNECT_INSTANCE_ARN")
        
        if env_id and not instance_id:
            instance_id = env_id
            put_ssm_parameter(id_param, env_id, f"Connect instance ID for {project}/{environment_name}")
        if env_arn and not instance_arn:
            instance_arn = env_arn
            put_ssm_parameter(arn_param, env_arn, f"Connect instance ARN for {project}/{environment_name}")
    
    return instance_id, instance_arn


def get_basic_queue_arn(project: str, environment_name: str) -> Optional[str]:
    """Fetch BasicQueue ARN from SSM parameter, with fallback to env vars."""
    param_name = f"/connect/{project}/{environment_name}/queue/BasicQueue/arn"
    queue_arn = get_ssm_parameter(param_name)
    
    if not queue_arn:
        instance_identifier = f"{project}-{environment_name}".replace("-", "_").upper()
        env_queue_arn = os.getenv(f"{instance_identifier}_BASIC_QUEUE_ARN")
        
        if env_queue_arn:
            put_ssm_parameter(param_name, env_queue_arn, f"BasicQueue ARN for {project}/{environment_name}")
            return env_queue_arn
    
    return queue_arn


_LEX_CLIENT = None


def _get_lex_client():
    """Get or create a cached Lex client."""
    global _LEX_CLIENT
    if _LEX_CLIENT is None:
        if boto3 is None:
            return None
        region = os.getenv("AWS_REGION") or os.getenv("CDK_DEFAULT_REGION") or "us-east-1"
        profile = os.getenv("AWS_PROFILE")
        
        session_kwargs = {"region_name": region}
        if profile:
            session_kwargs["profile_name"] = profile
        
        try:
            session = boto3.Session(**session_kwargs)
            _LEX_CLIENT = session.client("lexv2-models")
        except Exception:
            return None
    return _LEX_CLIENT


def lookup_lex_bot_alias_arn(bot_name: str, alias_name: str = "dev") -> Optional[str]:
    """
    Look up the ARN of a Lex bot alias from AWS.
    Returns None if the bot doesn't exist or the lookup fails.
    
    Args:
        bot_name: Name of the Lex bot
        alias_name: Name of the alias (default: "dev")
    
    Returns:
        The bot alias ARN if found, None otherwise
    """
    lex = _get_lex_client()
    if lex is None:
        return None
    
    try:
        # First, find the bot ID by listing bots and matching by name
        paginator = lex.get_paginator("list_bots")
        bot_id = None
        
        for page in paginator.paginate():
            for bot in page.get("botSummaries", []):
                if bot.get("botName") == bot_name:
                    bot_id = bot.get("botId")
                    break
            if bot_id:
                break
        
        if not bot_id:
            return None
        
        # Now find the alias
        alias_paginator = lex.get_paginator("list_bot_aliases")
        for page in alias_paginator.paginate(botId=bot_id):
            for alias in page.get("botAliasSummaries", []):
                if alias.get("botAliasName") == alias_name:
                    alias_id = alias.get("botAliasId")
                    # Construct the ARN
                    region = os.getenv("AWS_REGION") or os.getenv("CDK_DEFAULT_REGION") or "us-east-1"
                    account = os.getenv("CDK_DEFAULT_ACCOUNT") or _get_account_id()
                    if account:
                        return f"arn:aws:lex:{region}:{account}:bot-alias/{bot_id}/{alias_id}"
                    return None
        
        return None
    except Exception:
        return None


def _get_account_id() -> Optional[str]:
    """Get the AWS account ID from STS."""
    if boto3 is None:
        return None
    try:
        region = os.getenv("AWS_REGION") or os.getenv("CDK_DEFAULT_REGION") or "us-east-1"
        profile = os.getenv("AWS_PROFILE")
        session_kwargs = {"region_name": region}
        if profile:
            session_kwargs["profile_name"] = profile
        session = boto3.Session(**session_kwargs)
        sts = session.client("sts")
        return sts.get_caller_identity()["Account"]
    except Exception:
        return None


def ensure_all_ssm_placeholders(
    project: str,
    environment_name: str,
    domain: str,
    flow_names: list[str],
    module_names: list[str] | None = None,
    hours_keys: list[str] | None = None,
    lex_bot_names: list[str] | None = None,
    view_names: list[str] | None = None,
) -> int:
    """
    Create SSM placeholders for all resources that might be referenced by flows.
    This prevents CloudFormation errors when resolving SSM dynamic references
    at changeset creation time.
    
    Args:
        project: Project name (e.g., "ocio-aws")
        environment_name: Environment name (e.g., "dev")
        domain: Domain slug (e.g., "ocio", "ofos", "oft")
        flow_names: List of flow names to create placeholders for
        module_names: Optional list of module names
        hours_keys: Optional list of hours keys (e.g., ["ccu", "difs"])
        lex_bot_names: Optional list of Lex bot names
        view_names: Optional list of view names
    
    Returns:
        Number of placeholders created/ensured
    """
    import re
    created = 0
    placeholder = "PLACEHOLDER-WILL-BE-REPLACED"
    
    def _ensure(param: str, desc: str) -> bool:
        """Helper to ensure placeholder and track creation."""
        nonlocal created
        # Check if exists first
        existing = get_ssm_parameter(param)
        if not existing:
            success = put_ssm_parameter(param, placeholder, desc)
            if success:
                created += 1
                return True
        return False
    
    # Create flow placeholders
    for flow_name in flow_names:
        safe_name = re.sub(r"[^a-zA-Z0-9-]", "-", flow_name).lower()
        param = f"/connect/{project}/{environment_name}/flow/{safe_name}/arn"
        _ensure(param, f"Flow placeholder: {flow_name}")
    
    # Create inqueue flow placeholder
    _ensure(f"/connect/{project}/{environment_name}/flow/inqueue", "InQueue flow placeholder")
    
    # Create inqueue flow arn placeholder
    _ensure(f"/connect/{project}/{environment_name}/flow/ocfo-inqueue-flow/arn", "InQueue flow ARN placeholder")
    
    # Create module placeholders
    if module_names:
        for module_name in module_names:
            safe_name = re.sub(r"[^a-zA-Z0-9-]", "-", module_name).lower()
            _ensure(f"/connect/{project}/{environment_name}/module/{safe_name}", f"Module placeholder: {module_name}")
            _ensure(f"/connect/{project}/{environment_name}/module/{safe_name}/id", f"Module ID placeholder: {module_name}")
    
    # Create hours placeholders
    if hours_keys:
        for hours_key in hours_keys:
            safe_key = hours_key.lower().replace("_", "-")
            _ensure(f"/connect/{project}/{environment_name}/hours/{safe_key}-hours/arn", f"Hours placeholder: {hours_key}")
            _ensure(f"/connect/{project}/{environment_name}/hours/{hours_key}/id", f"Hours ID placeholder: {hours_key}")
            _ensure(f"/connect/{project}/{environment_name}/hours/{hours_key}", f"Hours legacy placeholder: {hours_key}")
    
    # Create Lex bot placeholders
    if lex_bot_names:
        for bot_name in lex_bot_names:
            # Lex bots use original case in SSM path
            _ensure(f"/connect/{project}/{environment_name}/lex/{bot_name}/aliases/dev/arn", f"Lex bot placeholder: {bot_name}")
    
    # Create view placeholders
    if view_names:
        for view_name in view_names:
            safe_name = re.sub(r"[^a-zA-Z0-9-]", "-", view_name).lower()
            _ensure(f"/connect/{project}/{environment_name}/views/{safe_name}/arn", f"View placeholder: {view_name}")
    
    if created > 0:
        print(f"[SSM] Created {created} new SSM placeholders for {project}/{environment_name}")
    return created

