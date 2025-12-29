import argparse
import json
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List

import boto3
from botocore.exceptions import BotoCoreError, ClientError


# Known default/built‑in resource names that ship with a fresh
# Amazon Connect instance. These are matched case‑insensitively
# and are excluded from export.
#
# Based on AWS documentation for sample/default flows, queues,
# prompts, and hours of operation:
# - Sample inbound flow
# - Sample queue configurations
# - Sample customer queue flow
# - Sample customer whisper flow
# - Sample agent whisper flow
# - Sample disconnect flow
# - Default customer queue (flow + prompt)
# - BasicQueue (default queue)
# - BasicHours / Basic Hours (default hours of operation)
#
# In addition to the explicit names below, anything whose *name*
# starts with \"Sample \" or \"Default \" is treated as default and
# skipped (per your requirement).
DEFAULT_CONTACT_FLOW_NAMES = {
    # Sample / default flows (names as shown in the console)
    "sample inbound flow",
    "sample outbound flow",
    "sample queue configurations",
    "sample customer queue flow",
    "sample customer whisper flow",
    "sample agent whisper flow",
    "sample disconnect flow",
    # Common sample transfer/hold patterns that ship with many templates
    "sample hold flow",
    "sample transfer to agent",
    "sample transfer to queue",
    # Default queue experience flow
    "default customer queue",
}

# AWS may add sample modules over time; treat any module whose
# name starts with \"Sample \" / \"Default \" as default even if not
# explicitly listed here.
DEFAULT_CONTACT_FLOW_MODULE_NAMES: set[str] = set()

DEFAULT_QUEUE_NAMES = {
    # Default standard queue
    "basicqueue",
}

DEFAULT_HOURS_OF_OPERATION_NAMES = {
    # Default 24x7 hours configuration
    "basichours",
    "basic hours",
}

DEFAULT_PROMPT_NAMES = {
    # Default prompts referenced by default flows
    "default customer queue",
    "default agent hold",
    "default customer hold",
    "default customer whisper",
    "default agent whisper",
}


def safe_name(name: str) -> str:
    """Return a filesystem-safe version of a resource name."""
    if not name:
        return "unnamed"
    cleaned = re.sub(r"[^A-Za-z0-9_.\-]", "_", name)
    return cleaned or "unnamed"


def is_default_resource(resource_type: str, name: str) -> bool:
    """Return True if the resource name is considered a built‑in default."""
    if not name:
        return False

    n = name.strip().lower()

    # Global rule: anything whose name starts with \"Sample \" or
    # \"Default \" is treated as default/built‑in.
    if n.startswith("sample "):
        return True
    if n.startswith("default "):
        return True

    if resource_type == "contact_flow":
        return n in DEFAULT_CONTACT_FLOW_NAMES
    if resource_type == "contact_flow_module":
        return n in DEFAULT_CONTACT_FLOW_MODULE_NAMES
    if resource_type == "queue":
        return n in DEFAULT_QUEUE_NAMES
    if resource_type == "hours_of_operation":
        return n in DEFAULT_HOURS_OF_OPERATION_NAMES
    if resource_type == "prompt":
        return n in DEFAULT_PROMPT_NAMES

    return False


def get_connect_client(profile: str, region: str):
    """Create a boto3 Amazon Connect client for the given profile and region."""
    session = boto3.Session(profile_name=profile, region_name=region)
    return session.client("connect")


def paginate(method, result_key: str, **kwargs) -> List[Dict[str, Any]]:
    """Generic paginator helper for AWS Connect list_* APIs that use NextToken."""
    items: List[Dict[str, Any]] = []
    next_token: str | None = None

    while True:
        call_args = dict(kwargs)
        if next_token:
            call_args["NextToken"] = next_token
        response = method(**call_args)
        items.extend(response.get(result_key, []))
        next_token = response.get("NextToken")
        if not next_token:
            break

    return items


def list_instances(connect_client) -> List[Dict[str, Any]]:
    """Return all Amazon Connect instances in the current region/account."""
    return paginate(connect_client.list_instances, "InstanceSummaryList")


def export_contact_flows(connect_client, instance: Dict[str, Any], instance_dir: Path) -> None:
    """Export all contact flows for a given instance into JSON files."""
    instance_id = instance["Id"]
    flows = paginate(
        connect_client.list_contact_flows,
        "ContactFlowSummaryList",
        InstanceId=instance_id,
        MaxResults=100,
    )

    flows_dir = instance_dir / "contact_flows"
    flows_dir.mkdir(parents=True, exist_ok=True)

    for summary in flows:
        contact_flow_id = summary["Id"]
        name = summary.get("Name") or contact_flow_id
        if is_default_resource("contact_flow", name):
            print(f"  Skipping default contact flow: {name} ({contact_flow_id})")
            continue
        print(f"  Exporting contact flow: {name} ({contact_flow_id})")
        try:
            resp = connect_client.describe_contact_flow(
                InstanceId=instance_id,
                ContactFlowId=contact_flow_id,
            )
            data = resp.get("ContactFlow", {})
        except (ClientError, BotoCoreError) as e:
            data = {"error": str(e), "summary": summary}

        file_path = flows_dir / f"{safe_name(name)}_{contact_flow_id}.json"
        with file_path.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)


def export_contact_flow_modules(connect_client, instance: Dict[str, Any], instance_dir: Path) -> None:
    """Export all contact flow modules for a given instance into JSON files."""
    instance_id = instance["Id"]
    modules = paginate(
        connect_client.list_contact_flow_modules,
        "ContactFlowModulesSummaryList",
        InstanceId=instance_id,
        MaxResults=100,
    )

    modules_dir = instance_dir / "contact_flow_modules"
    modules_dir.mkdir(parents=True, exist_ok=True)

    for summary in modules:
        module_id = summary["Id"]
        name = summary.get("Name") or module_id
        if is_default_resource("contact_flow_module", name):
            print(f"  Skipping default contact flow module: {name} ({module_id})")
            continue
        print(f"  Exporting contact flow module: {name} ({module_id})")
        try:
            resp = connect_client.describe_contact_flow_module(
                InstanceId=instance_id,
                ContactFlowModuleId=module_id,
            )
            data = resp.get("ContactFlowModule", {})
        except (ClientError, BotoCoreError) as e:
            data = {"error": str(e), "summary": summary}

        file_path = modules_dir / f"{safe_name(name)}_{module_id}.json"
        with file_path.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)


def export_queues(connect_client, instance: Dict[str, Any], instance_dir: Path) -> None:
    """Export all queues for a given instance into JSON files."""
    instance_id = instance["Id"]
    queues = paginate(
        connect_client.list_queues,
        "QueueSummaryList",
        InstanceId=instance_id,
        MaxResults=100,
    )

    queues_dir = instance_dir / "queues"
    queues_dir.mkdir(parents=True, exist_ok=True)

    for summary in queues:
        queue_id = summary["Id"]
        name = summary.get("Name") or queue_id
        if is_default_resource("queue", name):
            print(f"  Skipping default queue: {name} ({queue_id})")
            continue
        print(f"  Exporting queue: {name} ({queue_id})")
        try:
            resp = connect_client.describe_queue(
                InstanceId=instance_id,
                QueueId=queue_id,
            )
            data = resp.get("Queue", {})
        except (ClientError, BotoCoreError) as e:
            data = {"error": str(e), "summary": summary}

        file_path = queues_dir / f"{safe_name(name)}_{queue_id}.json"
        with file_path.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)


def export_hours_of_operation(connect_client, instance: Dict[str, Any], instance_dir: Path) -> None:
    """Export all Hours of Operation for a given instance into JSON files."""
    instance_id = instance["Id"]
    hours_list = paginate(
        connect_client.list_hours_of_operations,
        "HoursOfOperationSummaryList",
        InstanceId=instance_id,
        MaxResults=100,
    )

    hours_dir = instance_dir / "hours_of_operation"
    hours_dir.mkdir(parents=True, exist_ok=True)

    for summary in hours_list:
        hoo_id = summary["Id"]
        name = summary.get("Name") or hoo_id
        if is_default_resource("hours_of_operation", name):
            print(f"  Skipping default hours of operation: {name} ({hoo_id})")
            continue
        print(f"  Exporting hours of operation: {name} ({hoo_id})")
        try:
            resp = connect_client.describe_hours_of_operation(
                InstanceId=instance_id,
                HoursOfOperationId=hoo_id,
            )
            data = resp.get("HoursOfOperation", {})
        except (ClientError, BotoCoreError) as e:
            data = {"error": str(e), "summary": summary}

        file_path = hours_dir / f"{safe_name(name)}_{hoo_id}.json"
        with file_path.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)


def export_prompts(connect_client, instance: Dict[str, Any], instance_dir: Path) -> None:
    """Export all prompts for a given instance into JSON files (metadata only)."""
    instance_id = instance["Id"]
    prompts = paginate(
        connect_client.list_prompts,
        "PromptSummaryList",
        InstanceId=instance_id,
        MaxResults=100,
    )

    prompts_dir = instance_dir / "prompts"
    prompts_dir.mkdir(parents=True, exist_ok=True)

    for summary in prompts:
        prompt_id = summary["Id"]
        name = summary.get("Name") or prompt_id
        if is_default_resource("prompt", name):
            print(f"  Skipping default prompt: {name} ({prompt_id})")
            continue
        print(f"  Exporting prompt: {name} ({prompt_id})")
        try:
            resp = connect_client.describe_prompt(
                InstanceId=instance_id,
                PromptId=prompt_id,
            )
            data = resp.get("Prompt", {})
        except (ClientError, BotoCoreError) as e:
            data = {"error": str(e), "summary": summary}

        file_path = prompts_dir / f"{safe_name(name)}_{prompt_id}.json"
        with file_path.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)


def export_for_instance(connect_client, instance: Dict[str, Any], base_output_dir: Path) -> None:
    """Export all requested resources for a single Amazon Connect instance."""
    instance_id = instance["Id"]
    alias = instance.get("InstanceAlias") or instance_id
    instance_name = safe_name(alias)

    instance_dir = base_output_dir / instance_name
    instance_dir.mkdir(parents=True, exist_ok=True)

    print(f"Exporting resources for instance: {alias} ({instance_id})")

    export_contact_flows(connect_client, instance, instance_dir)
    export_contact_flow_modules(connect_client, instance, instance_dir)
    export_queues(connect_client, instance, instance_dir)
    export_hours_of_operation(connect_client, instance, instance_dir)
    export_prompts(connect_client, instance, instance_dir)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Export all Amazon Connect contact flows, contact flow modules, "
            "queues, prompts, and hours of operation for all instances in an "
            "account/region using boto3."
        )
    )
    parser.add_argument(
        "--profile",
        default="ocfo_test",
        help="AWS profile to use (default: ocfo_test)",
    )
    parser.add_argument(
        "--region",
        default="us-east-1",
        help="AWS region to use (default: us-east-1)",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help=(
            "Output directory for exports. Defaults to "
            "<script_dir>/flow_modules_queues_hoo_prompts_exports"
        ),
    )

    args = parser.parse_args()
    profile: str = args.profile
    region: str = args.region

    script_dir = Path(__file__).resolve().parent
    if args.output_dir:
        base_output_dir = Path(args.output_dir).expanduser().resolve()
    else:
        base_output_dir = script_dir / "flow_modules_queues_hoo_prompts_exports"

    if base_output_dir.exists():
        shutil.rmtree(base_output_dir, ignore_errors=True)
    base_output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Using AWS profile '{profile}' in region '{region}'.")
    print(f"Export directory: {base_output_dir}")

    try:
        connect_client = get_connect_client(profile, region)
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"Failed to create Amazon Connect client: {e}")

    try:
        instances = list_instances(connect_client)
    except (ClientError, BotoCoreError) as e:
        raise SystemExit(f"Failed to list Amazon Connect instances: {e}")

    if not instances:
        print("No Amazon Connect instances found in this region/account.")
        return

    print(f"Found {len(instances)} instance(s).")

    for instance in instances:
        print()
        export_for_instance(connect_client, instance, base_output_dir)

    print("\nExport complete.")


if __name__ == "__main__":
    main()
