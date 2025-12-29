import argparse
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

# Reuse AWS CLI helpers from the Lex export script
from export_lex_bots_latest import ensure_aws_cli_v2, invoke_aws_cli_json


@dataclass
class IntentCodeHookUsage:
    intent_id: Optional[str]
    intent_name: Optional[str]
    has_dialog_code_hook: bool
    has_fulfillment_code_hook: bool
    has_initial_response_code_hook: bool


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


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


def discover_intent_code_hooks(bot_dir: Path) -> Dict[str, List[Dict[str, Any]]]:
    """Return per-locale list of intents that have any code hook enabled.

    Structure:
      {
        "en_US": [
          {
            "intent_id": "...",
            "intent_name": "...",
            "has_dialog_code_hook": true,
            "has_fulfillment_code_hook": false,
            "has_initial_response_code_hook": true
          },
          ...
        ],
        ...
      }
    """

    result: Dict[str, List[Dict[str, Any]]] = {}

    locales_root = bot_dir / "BotLocales"
    if not locales_root.exists():
        return result

    for locale_dir in sorted(locales_root.iterdir()):
        if not locale_dir.is_dir():
            continue
        locale_id = locale_dir.name

        intents_root = locale_dir / "Intents"
        if not intents_root.exists():
            continue

        intents_with_hooks: List[Dict[str, Any]] = []

        for intent_json in intents_root.rglob("Intent.json"):
            try:
                data = load_json(intent_json)
            except Exception as exc:  # noqa: BLE001
                print(f"WARNING: Failed to load intent file {intent_json}: {exc}")
                continue

            dialog_cfg = data.get("dialogCodeHook") or {}
            fulfillment_cfg = data.get("fulfillmentCodeHook") or {}
            initial_cfg = (data.get("initialResponseSetting") or {}).get("codeHook") or {}

            usage = IntentCodeHookUsage(
                intent_id=data.get("identifier"),
                intent_name=data.get("name"),
                has_dialog_code_hook=bool(dialog_cfg.get("enabled")),
                has_fulfillment_code_hook=bool(fulfillment_cfg.get("enabled")),
                has_initial_response_code_hook=bool(
                    initial_cfg.get("enableCodeHookInvocation")
                ),
            )

            if (
                usage.has_dialog_code_hook
                or usage.has_fulfillment_code_hook
                or usage.has_initial_response_code_hook
            ):
                intents_with_hooks.append(asdict(usage))

        if intents_with_hooks:
            result[locale_id] = intents_with_hooks

    return result


def get_alias_lambda_mappings(
    bot_id: str, profile: str, region: str
) -> Dict[str, Dict[str, Any]]:
    """Return alias-level Lambda code hook configuration for a Lex bot.

    Structure:
      {
        "alias_id": {
          "bot_alias_name": str | None,
          "bot_alias_status": str | None,
          "bot_alias_arn": str | None,
          "locales": {
            "en_US": {
              "lambda_arn": str | None,
              "code_hook_interface_version": str | None,
            },
            ...
          },
        },
        ...
      }
    """

    aliases: Dict[str, Dict[str, Any]] = {}

    next_token: Optional[str] = None
    while True:
        args = [
            "lexv2-models",
            "list-bot-aliases",
            "--bot-id",
            bot_id,
            "--max-results",
            "100",
            "--profile",
            profile,
            "--region",
            region,
        ]
        if next_token:
            args += ["--next-token", next_token]

        resp = invoke_aws_cli_json(args) or {}
        summaries = resp.get("botAliasSummaries", [])

        for summary in summaries:
            alias_id = summary.get("botAliasId")
            if not alias_id:
                continue

            detail = invoke_aws_cli_json(
                [
                    "lexv2-models",
                    "describe-bot-alias",
                    "--bot-id",
                    bot_id,
                    "--bot-alias-id",
                    alias_id,
                    "--profile",
                    profile,
                    "--region",
                    region,
                ]
            ) or {}

            locale_settings = detail.get("botAliasLocaleSettings") or {}
            locales: Dict[str, Dict[str, Any]] = {}

            for locale_id, loc_cfg in locale_settings.items():
                code_hook_spec = (loc_cfg.get("codeHookSpecification") or {}).get(
                    "lambdaCodeHook"
                ) or {}
                locales[locale_id] = {
                    "lambda_arn": code_hook_spec.get("lambdaARN"),
                    "code_hook_interface_version": code_hook_spec.get(
                        "codeHookInterfaceVersion"
                    ),
                }

            aliases[alias_id] = {
                "bot_alias_name": detail.get("botAliasName"),
                "bot_alias_status": detail.get("botAliasStatus"),
                "bot_alias_arn": detail.get("botAliasArn"),
                "locales": locales,
            }

        next_token = resp.get("nextToken")
        if not next_token:
            break

    return aliases


def build_code_hook_mappings(
    profile: str, region: str, lex_root: Path
) -> Dict[str, Any]:
    """Build a JSON mapping of Lex code hooks to Lambda usage.

    The result tracks, for each bot/alias/locale, which Lambda ARN (if any)
    is configured as the Lambda code hook, and which intents in that locale
    have dialog/fulfillment/initial-response code hooks enabled.
    """

    ensure_aws_cli_v2()

    bots: Dict[str, Any] = {}
    lambda_index: Dict[str, Any] = {}

    if not lex_root.exists():
        return {"summary": {}, "bots": bots, "lambdas": lambda_index}

    for bot_dir in sorted(lex_root.iterdir()):
        if not bot_dir.is_dir():
            continue

        # Find the actual bot export directory (handles expanded/ subdirectory)
        export_dir = find_bot_export_dir(bot_dir)
        if not export_dir:
            print(f"WARNING: Could not find Bot.json in {bot_dir} or its subdirectories; skipping.")
            continue

        bot_json = export_dir / "Bot.json"
        if not bot_json.exists():
            print(f"WARNING: Bot.json not found at {bot_json}; skipping.")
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

        intent_hooks_by_locale = discover_intent_code_hooks(export_dir)
        alias_mappings = get_alias_lambda_mappings(bot_id, profile, region)

        bot_entry: Dict[str, Any] = {
            "bot_name": bot_name,
            "bot_directory_name": bot_dir.name,
            "aliases": {},
        }

        for alias_id, alias_info in alias_mappings.items():
            locales_payload: Dict[str, Any] = {}

            for locale_id, locale_info in alias_info.get("locales", {}).items():
                intents = intent_hooks_by_locale.get(locale_id, [])
                lambda_arn = locale_info.get("lambda_arn")

                locales_payload[locale_id] = {
                    "lambda_arn": lambda_arn,
                    "code_hook_interface_version": locale_info.get(
                        "code_hook_interface_version"
                    ),
                    "intents": intents,
                }

                if lambda_arn:
                    lam_entry = lambda_index.setdefault(lambda_arn, {"bots": []})
                    lam_entry["bots"].append(
                        {
                            "bot_id": bot_id,
                            "bot_name": bot_name,
                            "bot_directory_name": bot_dir.name,
                            "bot_alias_id": alias_id,
                            "bot_alias_name": alias_info.get("bot_alias_name"),
                            "bot_alias_arn": alias_info.get("bot_alias_arn"),
                            "locale_id": locale_id,
                        }
                    )

            bot_entry["aliases"][alias_id] = {
                "bot_alias_name": alias_info.get("bot_alias_name"),
                "bot_alias_status": alias_info.get("bot_alias_status"),
                "bot_alias_arn": alias_info.get("bot_alias_arn"),
                "locales": locales_payload,
            }

        bots[bot_id] = bot_entry

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "lex_root": str(lex_root),
        "bot_count": len(bots),
        "lambda_code_hook_count": len(lambda_index),
    }

    return {
        "summary": summary,
        "bots": bots,
        "lambdas": lambda_index,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Build a JSON mapping of Lex bot code hooks to Lambda usage "
            "(per bot/alias/locale/intent)."
        )
    )
    parser.add_argument(
        "--profile",
        default="ocfo_test",
        help="AWS profile (used for lexv2-models describe-bot-alias calls)",
    )
    parser.add_argument(
        "--region",
        default="us-east-1",
        help="AWS region (used for lexv2-models describe-bot-alias calls)",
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
        "--output",
        default=None,
        help=(
            "Output JSON file path. "
            "Defaults to <script_dir>/output/lex_code_hook_mappings.json"
        ),
    )

    args = parser.parse_args()

    script_dir = Path(__file__).resolve().parent

    lex_root = (
        Path(args.lex_dir).expanduser().resolve()
        if args.lex_dir
        else script_dir / "resources" / "lexbots"
    )

    if args.output:
        output_path = Path(args.output).expanduser().resolve()
    else:
        output_dir = script_dir / "output"
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / "lex_code_hook_mappings.json"

    print(f"Lex exports root: {lex_root}")
    print(f"Output file: {output_path}")

    mappings = build_code_hook_mappings(args.profile, args.region, lex_root)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(mappings, f, indent=2, default=str)

    print("Lex code hook mapping generation complete.")


if __name__ == "__main__":
    main()
