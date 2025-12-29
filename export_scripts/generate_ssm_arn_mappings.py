import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def slugify(value: str | None) -> str:
    """Create a safe SSM path segment from an arbitrary string."""
    if not value:
        return "unnamed"
    # Trim and replace spaces with underscores first
    value = value.strip().replace(" ", "_")
    # Replace any character that is not allowed in SSM parameter names with '_'
    # SSM allows letters, numbers, and the following 4 symbols: - _ . /
    value = re.sub(r"[^A-Za-z0-9_./-]", "_", value)
    return value or "unnamed"


def extract_lambda_function_name(lambda_arn: str) -> str:
    """Return the Lambda function name from a Lambda ARN."""
    # arn:aws:lambda:region:account:function:function-name
    parts = lambda_arn.split(":")
    if len(parts) >= 7 and parts[5] == "function":
        return parts[6]
    # Fallback: last segment after ':'
    return parts[-1]


def add_mapping(mappings: Dict[str, str], arn: str, ssm_name: str) -> None:
    """Add an ARN -> SSM mapping, avoiding conflicting duplicates."""
    existing = mappings.get(arn)
    if existing is None:
        mappings[arn] = ssm_name
    elif existing != ssm_name:
        # Keep the first one; just log to stdout so user can review.
        print(
            f"[WARN] ARN appears with different SSM names, keeping first: {arn}\n"
            f"       existing={existing}, ignored_new={ssm_name}",
        )


def process_contact_flows(
    mappings: Dict[str, str], env_name: str, flows: List[Dict[str, Any]], export_maps: Dict[str, Dict[str, str]]
) -> None:
    for flow in flows:
        flow_arn = flow.get("arn")
        flow_name = flow.get("name")
        if flow_arn:
            # Use logical name from export map if available, otherwise use name field
            logical_name = get_logical_name_from_arn(flow_arn, env_name, export_maps, flow_name)
            ssm = f"/connect/{slugify(env_name)}/contact_flows/{slugify(logical_name)}/arn"
            add_mapping(mappings, flow_arn, ssm)

        # Lex bot alias ARNs used in this flow
        for lex in flow.get("lex_bots", []) or []:
            alias_arn = lex.get("alias_arn")
            if alias_arn:
                bot_name = lex.get("bot_name") or lex.get("bot_id") or "lex-bot"
                alias_id = lex.get("bot_alias_id") or "default"
                ssm = (
                    f"/connect/{slugify(env_name)}/lex/{slugify(bot_name)}"
                    f"/aliases/{slugify(alias_id)}/arn"
                )
                add_mapping(mappings, alias_arn, ssm)

            # Bedrock KB ARNs associated via Lex
            kb_ids = lex.get("bedrock_kb_ids") or []
            kb_arns = lex.get("bedrock_kb_arns") or []
            for kb_id, kb_arn in zip(kb_ids, kb_arns):
                if kb_arn:
                    ssm = (
                        f"/connect/{slugify(env_name)}/bedrock/knowledge-bases/"
                        f"{slugify(kb_id)}/arn"
                    )
                    add_mapping(mappings, kb_arn, ssm)

        # Direct bedrock knowledge base ARNs on the flow
        for kb in flow.get("bedrock_knowledge_bases", []) or []:
            kb_arn = kb.get("arn")
            kb_id = kb.get("id") or "kb"
            if kb_arn:
                ssm = (
                    f"/connect/{slugify(env_name)}/bedrock/knowledge-bases/"
                    f"{slugify(kb_id)}/arn"
                )
                add_mapping(mappings, kb_arn, ssm)

        # Lambda ARNs used in the flow
        for lambda_arn in flow.get("lambda_arns", []) or []:
            if lambda_arn:
                fn_name = extract_lambda_function_name(lambda_arn)
                ssm = (
                    f"/connect/{slugify(env_name)}/lambdas/"
                    f"{slugify(fn_name)}/arn"
                )
                add_mapping(mappings, lambda_arn, ssm)


def process_contact_flow_modules(
    mappings: Dict[str, str], env_name: str, modules: List[Dict[str, Any]], export_maps: Dict[str, Dict[str, str]]
) -> None:
    for module in modules:
        module_arn = module.get("arn")
        module_name = module.get("name")
        if module_arn:
            # Use logical name from export map if available, otherwise use name field
            logical_name = get_logical_name_from_arn(module_arn, env_name, export_maps, module_name)
            ssm = (
                f"/connect/{slugify(env_name)}/contact_flow_modules/"
                f"{slugify(logical_name)}/arn"
            )
            add_mapping(mappings, module_arn, ssm)

        # Lex bot alias ARNs used in this module
        for lex in module.get("lex_bots", []) or []:
            alias_arn = lex.get("alias_arn")
            if alias_arn:
                bot_name = lex.get("bot_name") or lex.get("bot_id") or "lex-bot"
                alias_id = lex.get("bot_alias_id") or "default"
                ssm = (
                    f"/connect/{slugify(env_name)}/lex/{slugify(bot_name)}"
                    f"/aliases/{slugify(alias_id)}/arn"
                )
                add_mapping(mappings, alias_arn, ssm)

            kb_ids = lex.get("bedrock_kb_ids") or []
            kb_arns = lex.get("bedrock_kb_arns") or []
            for kb_id, kb_arn in zip(kb_ids, kb_arns):
                if kb_arn:
                    ssm = (
                        f"/connect/{slugify(env_name)}/bedrock/knowledge-bases/"
                        f"{slugify(kb_id)}/arn"
                    )
                    add_mapping(mappings, kb_arn, ssm)

        # Lambda ARNs used in the module
        for lambda_arn in module.get("lambda_arns", []) or []:
            if lambda_arn:
                fn_name = extract_lambda_function_name(lambda_arn)
                ssm = (
                    f"/connect/{slugify(env_name)}/lambdas/"
                    f"{slugify(fn_name)}/arn"
                )
                add_mapping(mappings, lambda_arn, ssm)


def process_queues(
    mappings: Dict[str, str], env_name: str, queues: List[Dict[str, Any]], export_maps: Dict[str, Dict[str, str]]
) -> None:
    for queue in queues:
        queue_arn = queue.get("arn")
        queue_name = queue.get("name")
        if queue_arn:
            # Use logical name from export map if available, otherwise use name field
            logical_name = get_logical_name_from_arn(queue_arn, env_name, export_maps, queue_name)
            ssm = f"/connect/{slugify(env_name)}/queues/{slugify(logical_name)}/arn"
            add_mapping(mappings, queue_arn, ssm)


def process_hours_of_operation(
    mappings: Dict[str, str], env_name: str, hours: List[Dict[str, Any]], export_maps: Dict[str, Dict[str, str]]
) -> None:
    """Process Hours of Operation and add ARN -> SSM mappings."""
    for hour in hours:
        hour_arn = hour.get("arn")
        hour_name = hour.get("name")
        if hour_arn:
            # Use logical name from export map if available, otherwise use name field
            logical_name = get_logical_name_from_arn(hour_arn, env_name, export_maps, hour_name)
            ssm = f"/connect/{slugify(env_name)}/hours_of_operation/{slugify(logical_name)}/arn"
            add_mapping(mappings, hour_arn, ssm)


def process_prompts(
    mappings: Dict[str, str], env_name: str, prompts: List[Dict[str, Any]], export_maps: Dict[str, Dict[str, str]]
) -> None:
    """Process Prompts and add ARN -> SSM mappings."""
    for prompt in prompts:
        prompt_arn = prompt.get("arn")
        prompt_name = prompt.get("name")
        if prompt_arn:
            # Use logical name from export map if available, otherwise use name field
            logical_name = get_logical_name_from_arn(prompt_arn, env_name, export_maps, prompt_name)
            ssm = f"/connect/{slugify(env_name)}/prompts/{slugify(logical_name)}/arn"
            add_mapping(mappings, prompt_arn, ssm)


def load_export_maps(connect_root: Path) -> Dict[str, Dict[str, str]]:
    """
    Load all _export_map.json files and create a mapping of resource ID -> logical name
    organized by instance alias.
    
    Returns: {
        "instance-alias": {
            "resource-id-uuid": "logical-name",
            ...
        },
        ...
    }
    """
    export_maps: Dict[str, Dict[str, str]] = {}
    
    if not connect_root.exists():
        return export_maps
    
    instances_dir = connect_root / "instances"
    if not instances_dir.exists():
        return export_maps
    
    for instance_dir in instances_dir.iterdir():
        if not instance_dir.is_dir():
            continue
        
        export_map_file = instance_dir / "_export_map.json"
        if not export_map_file.exists():
            continue
        
        try:
            with export_map_file.open("r", encoding="utf-8") as f:
                export_map_data = json.load(f)
            
            instance_alias = instance_dir.name
            id_to_name: Dict[str, str] = {}
            
            source_id_map = export_map_data.get("sourceIdToLogicalName", {})
            for resource_id, mapping in source_id_map.items():
                logical_name = mapping.get("logicalName")
                if logical_name:
                    id_to_name[resource_id] = logical_name
            
            if id_to_name:
                export_maps[instance_alias] = id_to_name
        except Exception as e:
            print(f"WARNING: Failed to load export map from {export_map_file}: {e}")
            continue
    
    return export_maps


def extract_resource_id_from_arn(arn: str) -> Optional[str]:
    """Extract the resource ID (UUID) from a Connect ARN."""
    # Pattern: arn:aws:connect:region:account:instance/instance-id/resource-type/resource-id
    match = re.search(r'/instance/[a-f0-9-]+/(?:contact-flow|flow-module|queue|operating-hours|prompt)/([a-f0-9-]+)', arn)
    if match:
        return match.group(1)
    return None


def get_logical_name_from_arn(
    arn: str,
    env_name: str,
    export_maps: Dict[str, Dict[str, str]],
    fallback_name: Optional[str] = None
) -> str:
    """
    Get the logical name for a resource ARN by looking it up in export maps.
    Falls back to fallback_name or extracts from ARN if not found.
    """
    resource_id = extract_resource_id_from_arn(arn)
    if resource_id and env_name in export_maps:
        logical_name = export_maps[env_name].get(resource_id)
        if logical_name:
            return logical_name
    
    # Fallback to provided name or extract from ARN
    if fallback_name:
        return fallback_name
    
    # Last resort: use resource ID
    return resource_id or "unknown"


def extract_embedded_arns_from_content(
    mappings: Dict[str, str], env_name: str, content: str
) -> None:
    """
    Extract embedded Connect ARNs from contact flow content.
    
    This finds ARNs for Hours of Operation, Prompts, and other resources
    that are embedded within the contact flow JSON content.
    """
    # Pattern to match Connect ARNs for various resource types
    arn_pattern = re.compile(
        r'arn:aws:connect:[a-z0-9-]+:\d+:instance/[a-f0-9-]+/'
        r'(operating-hours|prompt|queue|contact-flow|flow-module)/([a-f0-9-]+)'
    )
    
    for match in arn_pattern.finditer(content):
        full_arn = match.group(0)
        resource_type = match.group(1)
        resource_id = match.group(2)
        
        # Map resource type to SSM path segment
        type_mapping = {
            "operating-hours": "hours_of_operation",
            "prompt": "prompts",
            "queue": "queues",
            "contact-flow": "contact_flows",
            "flow-module": "contact_flow_modules",
        }
        
        ssm_type = type_mapping.get(resource_type, resource_type)
        
        # Use resource ID as name since we don't have the actual name here
        # This will be overwritten by named mappings if they exist
        if full_arn not in mappings:
            ssm = f"/connect/{slugify(env_name)}/{ssm_type}/{resource_id}/arn"
            add_mapping(mappings, full_arn, ssm)


def build_arn_ssm_mappings(data: Dict[str, Any], connect_root: Optional[Path] = None) -> Dict[str, Any]:
    mappings: Dict[str, str] = {}
    
    # Load export maps to resolve logical names from resource IDs
    if connect_root is None:
        # Try to infer from script location
        script_dir = Path(__file__).resolve().parent
        connect_root = script_dir / "resources" / "connect"
    
    export_maps = load_export_maps(connect_root)

    environments = data.get("environments", {}) or {}
    for env_name, env_data in environments.items():
        contact_flows = env_data.get("contact_flows", []) or []
        contact_flow_modules = env_data.get("contact_flow_modules", []) or []
        queues = env_data.get("queues", []) or []
        hours_of_operation = env_data.get("hours_of_operation", []) or []
        prompts = env_data.get("prompts", []) or []

        # Process main resource types
        process_contact_flows(mappings, env_name, contact_flows, export_maps)
        process_contact_flow_modules(mappings, env_name, contact_flow_modules, export_maps)
        process_queues(mappings, env_name, queues, export_maps)
        process_hours_of_operation(mappings, env_name, hours_of_operation, export_maps)
        process_prompts(mappings, env_name, prompts, export_maps)
        
        # Also extract embedded ARNs from contact flow content
        for flow in contact_flows:
            content = flow.get("content", "")
            if content:
                extract_embedded_arns_from_content(mappings, env_name, content)
                # Also process embedded ARNs with logical name lookup
                for match in re.finditer(
                    r'arn:aws:connect:[a-z0-9-]+:\d+:instance/[a-f0-9-]+/'
                    r'(operating-hours|prompt|queue|contact-flow|flow-module)/([a-f0-9-]+)',
                    content
                ):
                    full_arn = match.group(0)
                    resource_type = match.group(1)
                    resource_id = match.group(2)
                    
                    # Look up logical name
                    if resource_id in export_maps.get(env_name, {}):
                        logical_name = export_maps[env_name][resource_id]
                        type_mapping = {
                            "operating-hours": "hours_of_operation",
                            "prompt": "prompts",
                            "queue": "queues",
                            "contact-flow": "contact_flows",
                            "flow-module": "contact_flow_modules",
                        }
                        ssm_type = type_mapping.get(resource_type, resource_type)
                        ssm = f"/connect/{slugify(env_name)}/{ssm_type}/{slugify(logical_name)}/arn"
                        add_mapping(mappings, full_arn, ssm)
        
        for module in contact_flow_modules:
            content = module.get("content", "")
            if content:
                extract_embedded_arns_from_content(mappings, env_name, content)
                # Also process embedded ARNs with logical name lookup
                for match in re.finditer(
                    r'arn:aws:connect:[a-z0-9-]+:\d+:instance/[a-f0-9-]+/'
                    r'(operating-hours|prompt|queue|contact-flow|flow-module)/([a-f0-9-]+)',
                    content
                ):
                    full_arn = match.group(0)
                    resource_type = match.group(1)
                    resource_id = match.group(2)
                    
                    # Look up logical name
                    if resource_id in export_maps.get(env_name, {}):
                        logical_name = export_maps[env_name][resource_id]
                        type_mapping = {
                            "operating-hours": "hours_of_operation",
                            "prompt": "prompts",
                            "queue": "queues",
                            "contact-flow": "contact_flows",
                            "flow-module": "contact_flow_modules",
                        }
                        ssm_type = type_mapping.get(resource_type, resource_type)
                        ssm = f"/connect/{slugify(env_name)}/{ssm_type}/{slugify(logical_name)}/arn"
                        add_mapping(mappings, full_arn, ssm)

    # Process Lex bots from lex_bots section
    lex_bots = data.get("lex_bots", {}) or {}
    for bot_id, bot_info in lex_bots.items():
        bot_name = bot_info.get("bot_name") or bot_id
        # Get aliases from the bot info
        aliases = bot_info.get("aliases", {}) or {}
        for alias_id, alias_info in aliases.items():
            alias_arn = alias_info.get("bot_alias_arn")
            if alias_arn:
                # Determine environment from alias ARN or use first environment
                # For now, we'll need to infer from the mappings or use a default
                # Since Lex bots can be used across environments, we'll create mappings for all
                for env_name in environments.keys():
                    ssm = (
                        f"/connect/{slugify(env_name)}/lex/{slugify(bot_name)}"
                        f"/aliases/{slugify(alias_id)}/arn"
                    )
                    add_mapping(mappings, alias_arn, ssm)
        
        # Process Bedrock KB ARNs associated with this bot
        bedrock_kbs = bot_info.get("bedrock_knowledge_bases", []) or []
        for kb in bedrock_kbs:
            kb_arn = kb.get("arn")
            kb_id = kb.get("id") or "kb"
            if kb_arn:
                # Create mappings for all environments
                for env_name in environments.keys():
                    ssm = (
                        f"/connect/{slugify(env_name)}/bedrock/knowledge-bases/"
                        f"{slugify(kb_id)}/arn"
                    )
                    add_mapping(mappings, kb_arn, ssm)
    
    # Process Lambda ARNs from lambdas section if present
    lambdas_section = data.get("lambdas", {}) or {}
    for lambda_arn in lambdas_section.keys():
        if lambda_arn:
            fn_name = extract_lambda_function_name(lambda_arn)
            # Create mappings for all environments
            for env_name in environments.keys():
                ssm = (
                    f"/connect/{slugify(env_name)}/lambdas/"
                    f"{slugify(fn_name)}/arn"
                )
                add_mapping(mappings, lambda_arn, ssm)
    
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "flow_module_lex_bedrock_mappings.json",
        "arn_to_ssm_parameter": mappings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Generate ARN -> SSM parameter name mappings for all ARNs used "
            "in contact flows, contact flow modules, and queues."
        )
    )
    parser.add_argument(
        "--profile",
        default="ocfo_test",
        help="AWS profile (not used directly; provided for consistency across scripts)",
    )
    parser.add_argument(
        "--region",
        default="us-east-1",
        help="AWS region (not used directly; provided for consistency across scripts)",
    )
    default_input = os.path.join(
        os.path.dirname(__file__), "output", "flow_module_lex_bedrock_mappings.json"
    )
    default_output = os.path.join(
        os.path.dirname(__file__), "output", "arn_ssm_mappings.json"
    )

    parser.add_argument(
        "--input",
        "-i",
        dest="input_path",
        default=default_input,
        help=f"Path to input mappings JSON (default: {default_input})",
    )
    parser.add_argument(
        "--output",
        "-o",
        dest="output_path",
        default=default_output,
        help=f"Path to write ARN->SSM mappings JSON (default: {default_output})",
    )

    parser.add_argument(
        "--connect-dir",
        dest="connect_dir",
        default=None,
        help="Path to Connect exports directory (default: <script_dir>/resources/connect)",
    )
    
    args = parser.parse_args()

    with open(args.input_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    
    # Determine Connect exports directory
    if args.connect_dir:
        connect_root = Path(args.connect_dir).expanduser().resolve()
    else:
        script_dir = Path(__file__).resolve().parent
        connect_root = script_dir / "resources" / "connect"

    result = build_arn_ssm_mappings(data, connect_root)

    os.makedirs(os.path.dirname(args.output_path), exist_ok=True)
    if os.path.exists(args.output_path):
        os.remove(args.output_path)
    with open(args.output_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, sort_keys=True)

    print(f"Wrote ARN->SSM parameter mappings to: {args.output_path}")


if __name__ == "__main__":
    main()
