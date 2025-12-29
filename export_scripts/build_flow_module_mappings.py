import argparse
import json
import re
from typing import Optional
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


LEX_ARN_PREFIX = "arn:aws:lex:"
BEDROCK_ARN_PREFIX = "arn:aws:bedrock:"
LAMBDA_ARN_PREFIX = "arn:aws:lambda:"
BEDROCK_KB_ID_RE = re.compile(r"\bKB[A-Z0-9]{9}\b")


@dataclass
class BedrockKnowledgeBaseRef:
    arn: Optional[str]
    id: Optional[str]


@dataclass
class LexBotRef:
    alias_arn: str
    bot_id: Optional[str]
    bot_alias_id: Optional[str]
    bot_name: Optional[str]
    bot_directory_name: Optional[str]
    bedrock_kb_ids: List[str]
    bedrock_kb_arns: List[str]


def iter_strings(obj: Any) -> Iterable[str]:
    """Yield all string values from a nested JSON structure."""
    if isinstance(obj, dict):
        for value in obj.values():
            yield from iter_strings(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from iter_strings(item)
    elif isinstance(obj, str):
        yield obj


def load_json(path: Path) -> Any:
    """Load JSON from a file, raising a clear error on failure."""
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def parse_lex_alias_arn(alias_arn: str) -> tuple[Optional[str], Optional[str]]:
    """
    Parse a Lex V2 bot-alias ARN into (bot_id, alias_id).

    Expected format:
      arn:aws:lex:{region}:{account}:bot-alias/{bot_id}/{alias_id}
    """
    if "bot-alias/" not in alias_arn:
        return None, None

    try:
        after = alias_arn.split("bot-alias/", 1)[1]
        parts = after.split("/")
        if len(parts) >= 2:
            return parts[0], parts[1]
    except Exception:  # noqa: BLE001
        return None, None

    return None, None


def extract_account_id_from_arn(arn: str) -> Optional[str]:
    """Return the account id component from an ARN, if present."""
    parts = arn.split(":")
    if len(parts) >= 5:
        return parts[4] or None
    return None


def is_same_account(arn: str, account_id: Optional[str]) -> bool:
    """True if ARN belongs to the desired account (or no filter set)."""
    if not account_id:
        return True
    arn_account = extract_account_id_from_arn(arn)
    return arn_account == account_id


def find_bot_export_dir(bot_dir: Path) -> Optional[Path]:
    """
    Find the actual bot export directory in the new structure.
    
    New structure: resources/lexbots/<bot_name>/expanded/
    Old structure: lexbot_exports/<bot_name>/
    
    Returns the directory containing Bot.json, or None if not found.
    """
    # Check if this is the new structure (has expanded/ subdirectory)
    expanded_dir = bot_dir / "expanded"
    if expanded_dir.exists():
        # Check if Bot.json is directly in expanded/
        if (expanded_dir / "Bot.json").exists():
            return expanded_dir
        
        # Check for nested folder (from zip extraction)
        for subdir in expanded_dir.iterdir():
            if subdir.is_dir() and (subdir / "Bot.json").exists():
                return subdir
    
    # Check if Bot.json is directly in bot_dir (old structure or already expanded)
    if (bot_dir / "Bot.json").exists():
        return bot_dir
    
    return None


def scan_lex_bots(lex_root: Path) -> Dict[str, Dict[str, Any]]:
    """
    Scan exported Lex bot definitions to build a mapping:

      bot_id -> {
        "bot_name": str,
        "bot_directory_name": str,
        "bedrock_knowledge_bases": [
          {"arn": str, "id": str},
          ...
        ],
      }
    """
    bots: Dict[str, Dict[str, Any]] = {}

    if not lex_root.exists():
        return bots

    for bot_dir in sorted(lex_root.iterdir()):
        if not bot_dir.is_dir():
            continue
        
        # Skip special directories
        if bot_dir.name in ("iam_roles", "expanded"):
            continue

        # Find the actual bot export directory (handles both old and new structure)
        export_dir = find_bot_export_dir(bot_dir)
        if not export_dir:
            # Skip directories that don't contain bot exports
            continue

        bot_json = export_dir / "Bot.json"
        if not bot_json.exists():
            continue

        try:
            bot_data = load_json(bot_json)
        except Exception as exc:  # noqa: BLE001
            print(f"WARNING: Failed to load Lex bot file {bot_json}: {exc}")
            continue

        bot_id = bot_data.get("identifier")
        bot_name = bot_data.get("name")
        if not bot_id:
            print(f"WARNING: Lex bot in {bot_json} missing 'identifier'; skipping.")
            continue

        kb_arns: set[str] = set()
        kb_ids: set[str] = set()
        lambda_arns: set[str] = set()

        locales_root = export_dir / "BotLocales"
        if locales_root.exists():
            for locale_dir in sorted(locales_root.iterdir()):
                if not locale_dir.is_dir():
                    continue
                intents_root = locale_dir / "Intents"
                if not intents_root.exists():
                    continue

                for intent_json in intents_root.rglob("Intent.json"):
                    try:
                        intent_data = load_json(intent_json)
                    except Exception as exc:  # noqa: BLE001
                        print(f"WARNING: Failed to load intent file {intent_json}: {exc}")
                        continue

                    cfg = intent_data.get("bedrockAgentIntentConfiguration") or {}
                    kb_cfg = cfg.get("bedrockAgentIntentKnowledgeBaseConfiguration") or {}
                    kb_arn = kb_cfg.get("bedrockKnowledgeBaseArn")
                    if kb_arn:
                        kb_arns.add(kb_arn)
                        kb_ids.add(kb_arn.rsplit("/", 1)[-1])

                    # Also look for raw KB IDs and Lambda ARNs anywhere in the
                    # intent configuration.
                    for s in iter_strings(intent_data):
                        for kb_id in BEDROCK_KB_ID_RE.findall(s):
                            kb_ids.add(kb_id)
                        if LAMBDA_ARN_PREFIX in s:
                            for lam in re.findall(r"arn:aws:lambda:[^\s\"']+", s):
                                lambda_arns.add(lam)

        bots[bot_id] = {
            "bot_name": bot_name,
            "bot_directory_name": bot_dir.name,
            "bedrock_knowledge_bases": [
                {"arn": arn, "id": arn.rsplit("/", 1)[-1] if "/" in arn else None}
                for arn in sorted(kb_arns)
            ]
            + [
                {"arn": None, "id": kb_id}
                for kb_id in sorted(kb_ids)
                if not any(kb_id == kb["id"] for kb in [
                    {"arn": arn, "id": arn.rsplit("/", 1)[-1] if "/" in arn else None}
                    for arn in kb_arns
                ])
            ],
            "lambda_arns": sorted(lambda_arns),
        }

    return bots


def analyze_content_for_refs(
    raw_content: Any,
    lex_bots_by_id: Dict[str, Dict[str, Any]],
    account_id: Optional[str],
) -> tuple[List[LexBotRef], List[BedrockKnowledgeBaseRef], List[str]]:
    """
    Given a Contact Flow / Flow Module 'Content' field, return:
      - Lex bot references (via alias ARNs)
      - Bedrock knowledge base references (ARNs and/or IDs)
    """
    if raw_content is None:
        return [], [], []

    content: Any
    if isinstance(raw_content, str):
        try:
            content = json.loads(raw_content)
        except Exception:  # noqa: BLE001
            # If the embedded JSON cannot be parsed, fall back to scanning the raw string
            content = raw_content
    else:
        content = raw_content

    alias_map: Dict[str, LexBotRef] = {}
    kb_arns: set[str] = set()
    kb_ids: set[str] = set()
    lambda_arns: set[str] = set()

    # Walk all strings in the content payload
    for s in iter_strings(content):
        # Find Lex alias ARNs in this string
        if LEX_ARN_PREFIX in s:
            for alias_arn in re.findall(r"arn:aws:lex:[^\s\"']+", s):
                if not is_same_account(alias_arn, account_id):
                    continue
                bot_id, alias_id = parse_lex_alias_arn(alias_arn)
                bot_meta = lex_bots_by_id.get(bot_id or "", {})

                if alias_arn not in alias_map:
                    alias_map[alias_arn] = LexBotRef(
                        alias_arn=alias_arn,
                        bot_id=bot_id,
                        bot_alias_id=alias_id,
                        bot_name=bot_meta.get("bot_name"),
                        bot_directory_name=bot_meta.get("bot_directory_name"),
                        bedrock_kb_ids=[],
                        bedrock_kb_arns=[],
                    )

                # Pull any Bedrock KBs associated with this bot
                for kb in bot_meta.get("bedrock_knowledge_bases", []):
                    kb_arn = kb.get("arn")
                    kb_id = kb.get("id")
                    if kb_arn:
                        kb_arns.add(kb_arn)
                        if kb_arn not in alias_map[alias_arn].bedrock_kb_arns:
                            alias_map[alias_arn].bedrock_kb_arns.append(kb_arn)
                    if kb_id:
                        kb_ids.add(kb_id)
                        if kb_id not in alias_map[alias_arn].bedrock_kb_ids:
                            alias_map[alias_arn].bedrock_kb_ids.append(kb_id)

        # Find Bedrock ARNs in this string (may appear independently of Lex)
        if BEDROCK_ARN_PREFIX in s:
            for kb_arn in re.findall(r"arn:aws:bedrock:[^\s\"']+", s):
                if not is_same_account(kb_arn, account_id):
                    continue
                kb_arns.add(kb_arn)
                kb_ids.add(kb_arn.rsplit("/", 1)[-1])

        # Find raw KB IDs if they appear without an ARN
        for kb_id in BEDROCK_KB_ID_RE.findall(s):
            kb_ids.add(kb_id)

        # Find Lambda ARNs
        if LAMBDA_ARN_PREFIX in s:
            for lam in re.findall(r"arn:aws:lambda:[^\s\"']+", s):
                if not is_same_account(lam, account_id):
                    continue
                lambda_arns.add(lam)

    kb_refs: List[BedrockKnowledgeBaseRef] = []

    # First, create entries for ARNs (we can derive IDs)
    for arn in sorted(kb_arns):
        kb_id = arn.rsplit("/", 1)[-1] if "/" in arn else None
        kb_refs.append(BedrockKnowledgeBaseRef(arn=arn, id=kb_id))

    # Then, add any "orphan" KB IDs that didn't have an ARN
    for kb_id in sorted(kb_ids):
        if not any(ref.id == kb_id for ref in kb_refs):
            kb_refs.append(BedrockKnowledgeBaseRef(arn=None, id=kb_id))

    lex_refs = list(alias_map.values())
    return lex_refs, kb_refs, sorted(lambda_arns)


def process_instance_dir(
    instance_dir: Path,
    lex_bots_by_id: Dict[str, Dict[str, Any]],
    account_id: Optional[str],
) -> Dict[str, Any]:
    """
    Process a single instance export directory (e.g., oft-aws-test) and return
    a structured mapping for all flows, modules, queues, HOO, and prompts.
    
    Supports both old format (contact_flows/, contact_flow_modules/, hours_of_operation/)
    and new CDK format (flows/, modules/, hours/).
    """
    result: Dict[str, Any] = {
        "contact_flows": [],
        "contact_flow_modules": [],
        "queues": [],
        "hours_of_operation": [],
        "prompts": [],
    }

    # Contact flows - try new format first (flows/), then old format (contact_flows/)
    flows_dir = instance_dir / "flows"
    raw_flows_dir = instance_dir / "raw" / "flows"
    if not flows_dir.exists():
        flows_dir = instance_dir / "contact_flows"
    
    if flows_dir.exists():
        for path in sorted(flows_dir.glob("*.json")):
            try:
                data = load_json(path)
            except Exception as exc:  # noqa: BLE001
                print(f"WARNING: Failed to load contact flow {path}: {exc}")
                continue

            # Handle both old format (Content, Name, Id, Arn) and new format (content, name, logicalName)
            content = data.get("Content") or data.get("content")
            name = data.get("Name") or data.get("name")
            flow_id = data.get("Id") or data.get("id")
            flow_type = data.get("Type") or data.get("type")
            flow_arn = data.get("Arn") or data.get("arn")
            
            # For new format, try to get ARN from raw file if not in processed file
            if not flow_arn and flow_id and raw_flows_dir.exists():
                # Look for raw file matching this flow (format: <logicalName>_<id>.json)
                logical_name = data.get("logicalName") or data.get("name") or path.stem
                for raw_path in raw_flows_dir.glob(f"{logical_name}_*.json"):
                    try:
                        raw_data = load_json(raw_path)
                        flow_arn = raw_data.get("Arn") or flow_arn
                        # Also get Content from raw if not in processed
                        if not content:
                            content = raw_data.get("Content")
                        break
                    except Exception:  # noqa: BLE001
                        continue
            
            # If content is a string (from raw file), parse it
            if isinstance(content, str):
                try:
                    content = json.loads(content)
                except Exception:  # noqa: BLE001
                    pass
            
            lex_refs, kb_refs, lambda_arns = analyze_content_for_refs(
                content, lex_bots_by_id, account_id
            )

            result["contact_flows"].append(
                {
                    "file": str(path.relative_to(instance_dir)),
                    "name": name,
                    "id": flow_id,
                    "type": flow_type,
                    "arn": flow_arn,
                    "content": json.dumps(content) if content and isinstance(content, dict) else (content or ""),
                    "lex_bots": [asdict(ref) for ref in lex_refs],
                    "bedrock_knowledge_bases": [asdict(ref) for ref in kb_refs],
                    "lambda_arns": lambda_arns,
                }
            )

    # Contact flow modules - try new format first (modules/), then old format (contact_flow_modules/)
    modules_dir = instance_dir / "modules"
    raw_modules_dir = instance_dir / "raw" / "modules"
    if not modules_dir.exists():
        modules_dir = instance_dir / "contact_flow_modules"
    
    if modules_dir.exists():
        for path in sorted(modules_dir.glob("*.json")):
            try:
                data = load_json(path)
            except Exception as exc:  # noqa: BLE001
                print(f"WARNING: Failed to load contact flow module {path}: {exc}")
                continue

            # Handle both old format (Content, Name, Id, Arn) and new format (content, name, logicalName)
            content = data.get("Content") or data.get("content")
            name = data.get("Name") or data.get("name")
            module_id = data.get("Id") or data.get("id")
            module_type = data.get("Type") or data.get("type")
            module_arn = data.get("Arn") or data.get("arn")
            
            # For new format, try to get ARN from raw file if not in processed file
            if not module_arn and module_id and raw_modules_dir.exists():
                # Look for raw file matching this module (format: <logicalName>_<id>.json)
                logical_name = data.get("logicalName") or data.get("name") or path.stem
                for raw_path in raw_modules_dir.glob(f"{logical_name}_*.json"):
                    try:
                        raw_data = load_json(raw_path)
                        module_arn = raw_data.get("Arn") or module_arn
                        # Also get Content from raw if not in processed
                        if not content:
                            content = raw_data.get("Content")
                        break
                    except Exception:  # noqa: BLE001
                        continue
            
            # If content is a string (from raw file), parse it
            if isinstance(content, str):
                try:
                    content = json.loads(content)
                except Exception:  # noqa: BLE001
                    pass
            
            lex_refs, kb_refs, lambda_arns = analyze_content_for_refs(
                content, lex_bots_by_id, account_id
            )

            result["contact_flow_modules"].append(
                {
                    "file": str(path.relative_to(instance_dir)),
                    "name": name,
                    "id": module_id,
                    "type": module_type,
                    "arn": module_arn,
                    "content": json.dumps(content) if content and isinstance(content, dict) else (content or ""),
                    "lex_bots": [asdict(ref) for ref in lex_refs],
                    "bedrock_knowledge_bases": [asdict(ref) for ref in kb_refs],
                    "lambda_arns": lambda_arns,
                }
            )

    # Queues
    queues_dir = instance_dir / "queues"
    if queues_dir.exists():
        for path in sorted(queues_dir.glob("*.json")):
            try:
                data = load_json(path)
            except Exception as exc:  # noqa: BLE001
                print(f"WARNING: Failed to load queue {path}: {exc}")
                continue

            # Some queue files are only error shells from failed DescribeQueue
            # calls (e.g., missing resources) and only contain a nested
            # summary with an ID. Per requirement, ignore those so they don't
            # clutter the mapping.
            if "error" in data and "summary" in data:
                continue

            name = data.get("Name") or data.get("name")
            queue_id = data.get("QueueId") or data.get("queueId") or data.get("id")
            queue_arn = data.get("QueueArn") or data.get("queueArn") or data.get("arn")

            # If we still don't have any meaningful identifier (no name/id/arn),
            # skip this queue entry entirely.
            if not any([name, queue_id, queue_arn]):
                continue

            result["queues"].append(
                {
                    "file": str(path.relative_to(instance_dir)),
                    "name": name,
                    "id": queue_id,
                    "arn": queue_arn,
                }
            )

    # Hours of operation - try new format first (hours/), then old format (hours_of_operation/)
    hoo_dir = instance_dir / "hours"
    if not hoo_dir.exists():
        hoo_dir = instance_dir / "hours_of_operation"
    
    if hoo_dir.exists():
        for path in sorted(hoo_dir.glob("*.json")):
            try:
                data = load_json(path)
            except Exception as exc:  # noqa: BLE001
                print(f"WARNING: Failed to load hours of operation {path}: {exc}")
                continue

            name = data.get("Name") or data.get("name")
            hoo_id = data.get("HoursOfOperationId") or data.get("hoursOfOperationId") or data.get("id")
            hoo_arn = data.get("HoursOfOperationArn") or data.get("hoursOfOperationArn") or data.get("arn")

            result["hours_of_operation"].append(
                {
                    "file": str(path.relative_to(instance_dir)),
                    "name": name,
                    "id": hoo_id,
                    "arn": hoo_arn,
                }
            )

    # Prompts
    prompts_dir = instance_dir / "prompts"
    if prompts_dir.exists():
        for path in sorted(prompts_dir.glob("*.json")):
            try:
                data = load_json(path)
            except Exception as exc:  # noqa: BLE001
                print(f"WARNING: Failed to load prompt {path}: {exc}")
                continue

            name = data.get("Name") or data.get("name")
            prompt_id = data.get("PromptId") or data.get("promptId") or data.get("id")
            prompt_arn = data.get("PromptARN") or data.get("promptARN") or data.get("arn")

            result["prompts"].append(
                {
                    "file": str(path.relative_to(instance_dir)),
                    "name": name,
                    "id": prompt_id,
                    "arn": prompt_arn,
                }
            )

    return result


def build_mappings(
    flows_root: Path,
    lex_root: Path,
    dynamodb_root: Path,
    account_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build the comprehensive mapping for all instances."""
    lex_bots_by_id = scan_lex_bots(lex_root)

    environments: Dict[str, Any] = {}

    if flows_root.exists():
        # Handle both old format (direct instance dirs) and new format (instances/ subdirectory)
        instances_dir = flows_root / "instances"
        if instances_dir.exists():
            # New format: resources/connect/instances/<instance-alias>/
            search_root = instances_dir
        else:
            # Old format: flow_modules_queues_hoo_prompts_exports/<instance-alias>/
            search_root = flows_root
        
        for instance_dir in sorted(search_root.iterdir()):
            if not instance_dir.is_dir():
                continue
            env_name = instance_dir.name
            print(f"Processing instance directory: {env_name}")
            environments[env_name] = process_instance_dir(
                instance_dir, lex_bots_by_id, account_id
            )

    # Attach DynamoDB table metadata per environment if available.
    dynamodb_tables: Dict[str, Any] = {}
    if dynamodb_root.exists():
        for path in sorted(dynamodb_root.glob("*.json")):
            try:
                data = load_json(path)
            except Exception as exc:  # noqa: BLE001
                print(f"WARNING: Failed to load DynamoDB export {path}: {exc}")
                continue

            table_desc = data.get("TableDescription") or {}
            table_name = table_desc.get("TableName")
            table_arn = table_desc.get("TableArn")
            table_id = table_desc.get("TableId")

            # Derive environment name from filename prefix, e.g.
            #   oft-aws-test-faq-content.json -> oft-aws-test
            env_name = path.stem.split("-faq-content")[0]

            env_entry = dynamodb_tables.setdefault(env_name, {"tables": []})
            env_entry["tables"].append(
                {
                    "file": str(path.name),
                    "table_name": table_name,
                    "table_arn": table_arn,
                    "table_id": table_id,
                }
            )

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "flows_root": str(flows_root),
        "lex_root": str(lex_root),
        "dynamodb_root": str(dynamodb_root),
        "account_id_filter": account_id,
        "environment_count": len(environments),
        "lex_bot_count": len(lex_bots_by_id),
        "dynamodb_env_count": len(dynamodb_tables),
    }

    return {
        "summary": summary,
        "environments": environments,
        "lex_bots": lex_bots_by_id,
        "dynamodb": dynamodb_tables,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Build a JSON mapping of Amazon Connect contact flows, flow modules, "
            "queues, hours of operation, and prompts, including any referenced "
            "Lex bots and Bedrock knowledge bases."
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
    parser.add_argument(
        "--account-id",
        default=None,
        help="Account ID to filter ARNs. ARNs from other accounts are ignored.",
    )
    parser.add_argument(
        "--flows-dir",
        default=None,
        help=(
            "Root directory containing flow/module/queue/HOO/prompt exports. "
            "Defaults to <script_dir>/flow_modules_queues_hoo_prompts_exports"
        ),
    )
    parser.add_argument(
        "--lex-dir",
        default=None,
        help=(
            "Root directory containing Lex V2 bot exports. "
            "Defaults to <script_dir>/lexbot_exports"
        ),
    )
    parser.add_argument(
        "--dynamodb-dir",
        default=None,
        help=(
            "Root directory containing DynamoDB table description exports. "
            "Defaults to <script_dir>/dynamodb_exports"
        ),
    )
    parser.add_argument(
        "--output",
        default=None,
        help=(
            "Output JSON file path. "
            "Defaults to <script_dir>/output/flow_module_lex_bedrock_mappings.json"
        ),
    )

    args = parser.parse_args()

    script_dir = Path(__file__).resolve().parent

    flows_root = (
        Path(args.flows_dir).expanduser().resolve()
        if args.flows_dir
        else script_dir / "resources" / "connect"
    )
    lex_root = (
        Path(args.lex_dir).expanduser().resolve()
        if args.lex_dir
        else script_dir / "resources" / "lexbots"
    )
    dynamodb_root = (
        Path(args.dynamodb_dir).expanduser().resolve()
        if args.dynamodb_dir
        else script_dir / "dynamodb_exports"
    )

    if args.output:
        output_path = Path(args.output).expanduser().resolve()
    else:
        output_dir = script_dir / "output"
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / "flow_module_lex_bedrock_mappings.json"

    print(f"Flows root: {flows_root}")
    print(f"Lex exports root: {lex_root}")
    print(f"DynamoDB exports root: {dynamodb_root}")
    print(f"Output file: {output_path}")

    mappings = build_mappings(flows_root, lex_root, dynamodb_root, args.account_id)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(mappings, f, indent=2, default=str)

    print("Mapping generation complete.")


if __name__ == "__main__":
    main()

