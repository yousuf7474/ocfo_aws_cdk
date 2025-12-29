#!/usr/bin/env python3
"""
AWS Lex Bots Validation Script
Validates deployed Lex V2 bots against local resource definitions.
Checks: bots, intents, slots, utterances, Bedrock KB references

Uses multiprocessing for faster execution.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any, Set, Tuple


@dataclass
class IntentValidation:
    """Stores validation results for an intent."""
    intent_name: str
    status: str  # 'OK', 'MISSING', 'SLOT_MISSING', 'UTTERANCE_DIFF', 'KB_MISSING'
    local_config: Optional[Dict] = None
    deployed_config: Optional[Dict] = None
    differences: List[str] = field(default_factory=list)
    missing_slots: List[str] = field(default_factory=list)
    missing_utterances: List[str] = field(default_factory=list)


@dataclass
class BotValidation:
    """Stores validation results for a bot."""
    bot_name: str
    status: str  # 'OK', 'MISSING', 'NAME_CHANGED', 'CONFIG_DIFF'
    bot_id: str = ""
    alias_name: str = ""
    alias_id: str = ""
    local_config: Optional[Dict] = None
    deployed_config: Optional[Dict] = None
    differences: List[str] = field(default_factory=list)
    intents: List[IntentValidation] = field(default_factory=list)
    bedrock_kb_issues: List[str] = field(default_factory=list)


class LexBotValidator:
    """Validates AWS Lex V2 bots against local definitions."""
    
    def __init__(self, resources_path: str, region: str = "us-east-1", bedrock_kb_arns: Optional[List[str]] = None,
                 aws_profile: Optional[str] = None, account_id: Optional[str] = None):
        self.resources_path = Path(resources_path)
        self.region = region
        self.lexbots_path = self.resources_path / "lexbots"
        self.validation_results: List[BotValidation] = []
        self.bedrock_kb_arns = set(bedrock_kb_arns or [])  # Set of valid KB ARNs/IDs
        self.validate_kb = len(self.bedrock_kb_arns) > 0  # Only validate KB if ARNs provided
        self.aws_profile = aws_profile
        self.account_id = account_id
        
    def run_aws_cli(self, command: List[str]) -> Optional[Dict]:
        """Execute AWS CLI command and return JSON result."""
        try:
            full_cmd = ["aws"] + command + ["--region", self.region, "--output", "json"]
            if self.aws_profile:
                full_cmd.extend(["--profile", self.aws_profile])
            result = subprocess.run(full_cmd, capture_output=True, text=True, timeout=60)
            if result.returncode == 0 and result.stdout.strip():
                return json.loads(result.stdout)
            return None
        except (subprocess.TimeoutExpired, json.JSONDecodeError, Exception) as e:
            print(f"  [ERROR] CLI command failed: {e}")
            return None

    def list_deployed_bots(self) -> Dict[str, Dict]:
        """List all deployed Lex V2 bots."""
        bots = {}
        next_token = None
        
        while True:
            cmd = ["lexv2-models", "list-bots"]
            if next_token:
                cmd.extend(["--next-token", next_token])
            
            result = self.run_aws_cli(cmd)
            if result and "botSummaries" in result:
                for bot in result["botSummaries"]:
                    bots[bot["botName"]] = bot
                next_token = result.get("nextToken")
                if not next_token:
                    break
            else:
                break
        return bots

    def get_bot_details(self, bot_id: str) -> Optional[Dict]:
        """Get detailed bot configuration."""
        cmd = ["lexv2-models", "describe-bot", "--bot-id", bot_id]
        return self.run_aws_cli(cmd)

    def list_bot_aliases(self, bot_id: str) -> Dict[str, Dict]:
        """List all aliases for a bot."""
        aliases = {}
        next_token = None
        
        while True:
            cmd = ["lexv2-models", "list-bot-aliases", "--bot-id", bot_id]
            if next_token:
                cmd.extend(["--next-token", next_token])
            
            result = self.run_aws_cli(cmd)
            if result and "botAliasSummaries" in result:
                for alias in result["botAliasSummaries"]:
                    aliases[alias["botAliasName"]] = alias
                next_token = result.get("nextToken")
                if not next_token:
                    break
            else:
                break
        return aliases

    def list_bot_locales(self, bot_id: str, bot_version: str = "DRAFT") -> Dict[str, Dict]:
        """List all locales for a bot."""
        locales = {}
        next_token = None
        
        while True:
            cmd = ["lexv2-models", "list-bot-locales", "--bot-id", bot_id, "--bot-version", bot_version]
            if next_token:
                cmd.extend(["--next-token", next_token])
            
            result = self.run_aws_cli(cmd)
            if result and "botLocaleSummaries" in result:
                for locale in result["botLocaleSummaries"]:
                    locales[locale["localeId"]] = locale
                next_token = result.get("nextToken")
                if not next_token:
                    break
            else:
                break
        return locales

    def list_intents(self, bot_id: str, bot_version: str, locale_id: str) -> Dict[str, Dict]:
        """List all intents for a bot locale."""
        intents = {}
        next_token = None
        
        while True:
            cmd = ["lexv2-models", "list-intents", 
                   "--bot-id", bot_id, 
                   "--bot-version", bot_version,
                   "--locale-id", locale_id]
            if next_token:
                cmd.extend(["--next-token", next_token])
            
            result = self.run_aws_cli(cmd)
            if result and "intentSummaries" in result:
                for intent in result["intentSummaries"]:
                    intents[intent["intentName"]] = intent
                next_token = result.get("nextToken")
                if not next_token:
                    break
            else:
                break
        return intents

    def get_intent_details(self, bot_id: str, bot_version: str, locale_id: str, intent_id: str) -> Optional[Dict]:
        """Get detailed intent configuration."""
        cmd = ["lexv2-models", "describe-intent",
               "--bot-id", bot_id,
               "--bot-version", bot_version,
               "--locale-id", locale_id,
               "--intent-id", intent_id]
        return self.run_aws_cli(cmd)

    def list_slots(self, bot_id: str, bot_version: str, locale_id: str, intent_id: str) -> Dict[str, Dict]:
        """List all slots for an intent."""
        slots = {}
        next_token = None
        
        while True:
            cmd = ["lexv2-models", "list-slots",
                   "--bot-id", bot_id,
                   "--bot-version", bot_version,
                   "--locale-id", locale_id,
                   "--intent-id", intent_id]
            if next_token:
                cmd.extend(["--next-token", next_token])
            
            result = self.run_aws_cli(cmd)
            if result and "slotSummaries" in result:
                for slot in result["slotSummaries"]:
                    slots[slot["slotName"]] = slot
                next_token = result.get("nextToken")
                if not next_token:
                    break
            else:
                break
        return slots

    def get_slot_details(self, bot_id: str, bot_version: str, locale_id: str, intent_id: str, slot_id: str) -> Optional[Dict]:
        """Get detailed slot configuration."""
        cmd = ["lexv2-models", "describe-slot",
               "--bot-id", bot_id,
               "--bot-version", bot_version,
               "--locale-id", locale_id,
               "--intent-id", intent_id,
               "--slot-id", slot_id]
        return self.run_aws_cli(cmd)

    def load_local_bot_config(self, bot_dir: Path) -> Dict:
        """Load local bot configuration from expanded directory."""
        config = {
            "bot": None,
            "deploy": None,
            "locales": {}
        }
        
        # Load bot.json
        bot_json = bot_dir / "expanded" / "Bot.json"
        if bot_json.exists():
            with open(bot_json, 'r', encoding='utf-8') as f:
                config["bot"] = json.load(f)
        
        # Load deploy.json
        deploy_json = bot_dir / "deploy.json"
        if deploy_json.exists():
            with open(deploy_json, 'r', encoding='utf-8') as f:
                config["deploy"] = json.load(f)
        
        # Load locales
        bot_locales_dir = bot_dir / "expanded" / "BotLocales"
        if bot_locales_dir.exists():
            for locale_dir in bot_locales_dir.iterdir():
                if locale_dir.is_dir():
                    locale_id = locale_dir.name
                    config["locales"][locale_id] = {
                        "locale": None,
                        "intents": {}
                    }
                    
                    # Load BotLocale.json
                    locale_json = locale_dir / "BotLocale.json"
                    if locale_json.exists():
                        with open(locale_json, 'r', encoding='utf-8') as f:
                            config["locales"][locale_id]["locale"] = json.load(f)
                    
                    # Load intents
                    intents_dir = locale_dir / "Intents"
                    if intents_dir.exists():
                        for intent_dir in intents_dir.iterdir():
                            if intent_dir.is_dir():
                                intent_name = intent_dir.name
                                intent_config = {"intent": None, "slots": {}}
                                
                                # Load Intent.json
                                intent_json = intent_dir / "Intent.json"
                                if intent_json.exists():
                                    with open(intent_json, 'r', encoding='utf-8') as f:
                                        intent_config["intent"] = json.load(f)
                                
                                # Load slots
                                slots_dir = intent_dir / "Slots"
                                if slots_dir.exists():
                                    for slot_dir in slots_dir.iterdir():
                                        if slot_dir.is_dir():
                                            slot_json = slot_dir / "Slot.json"
                                            if slot_json.exists():
                                                with open(slot_json, 'r', encoding='utf-8') as f:
                                                    intent_config["slots"][slot_dir.name] = json.load(f)
                                
                                config["locales"][locale_id]["intents"][intent_name] = intent_config
        
        return config

    def extract_bedrock_kb_references(self, config: Dict) -> Set[str]:
        """Extract Bedrock Knowledge Base ARNs from bot configuration."""
        kb_arns = set()
        
        for locale_id, locale_config in config.get("locales", {}).items():
            for intent_name, intent_config in locale_config.get("intents", {}).items():
                intent = intent_config.get("intent", {})
                if intent:
                    # Check for QnA intent with Bedrock KB
                    qna_config = intent.get("qnAIntentConfiguration", {})
                    if qna_config:
                        data_source = qna_config.get("dataSourceConfiguration", {})
                        if data_source:
                            bedrock_config = data_source.get("bedrockKnowledgeStoreConfiguration", {})
                            if bedrock_config:
                                kb_arn = bedrock_config.get("bedrockKnowledgeBaseArn")
                                if kb_arn:
                                    kb_arns.add(kb_arn)
        
        return kb_arns

    def validate_bot_name_pattern(self, bot_name: str) -> Tuple[bool, Optional[str]]:
        """Validate bot name matches pattern: {ocio|oft|otr|ofos}-aws-*-{dev|test|prod} or {ocio|oft|otr|ofos}-aws-*-ocfo-{dev|test|prod}"""
        # Pattern 1: {prefix}-aws-*-{env} (e.g., ocio-aws-botname-test)
        # Pattern 2: {prefix}-aws-*-ocfo-{env} (e.g., ocio-aws-botname-ocfo-test)
        pattern1 = r'^(ocio|oft|otr|ofos)-aws-.+-(dev|test|prod)$'
        pattern2 = r'^(ocio|oft|otr|ofos)-aws-.+-ocfo-(dev|test|prod)$'
        
        match1 = re.match(pattern1, bot_name)
        match2 = re.match(pattern2, bot_name)
        
        if match1 or match2:
            return True, None
        else:
            return False, f"Bot name '{bot_name}' does not match required pattern: {{ocio|oft|otr|ofos}}-aws-*-{{dev|test|prod}} or {{ocio|oft|otr|ofos}}-aws-*-ocfo-{{dev|test|prod}}"

    def verify_bedrock_kb(self, kb_arn: str) -> bool:
        """Verify if a Bedrock Knowledge Base exists."""
        # If KB ARNs/IDs were provided, check against the list
        if self.bedrock_kb_arns:
            # Check if the ARN or ID is in the provided list
            kb_id = kb_arn.split("/")[-1] if "/" in kb_arn else kb_arn
            # Check both full ARN and just the ID
            if kb_arn in self.bedrock_kb_arns or kb_id in self.bedrock_kb_arns:
                return True
            return False
        
        # Otherwise, try to verify via AWS API
        # Extract KB ID from ARN
        # arn:aws:bedrock:region:account:knowledge-base/kb-id
        try:
            kb_id = kb_arn.split("/")[-1]
            cmd = ["bedrock-agent", "get-knowledge-base", "--knowledge-base-id", kb_id]
            result = self.run_aws_cli(cmd)
            return result is not None and "knowledgeBase" in result
        except Exception:
            return False

    def compare_utterances(self, local_utterances: List[Dict], deployed_utterances: List[Dict]) -> List[str]:
        """Compare local and deployed utterances."""
        local_set = set(u.get("utterance", "") for u in (local_utterances or []))
        deployed_set = set(u.get("utterance", "") for u in (deployed_utterances or []))
        
        missing = local_set - deployed_set
        return list(missing)

    def validate_bot(self, bot_dir: Path) -> BotValidation:
        """Validate a single Lex bot."""
        bot_name = bot_dir.name
        print(f"\n  Validating Bot: {bot_name}")
        
        # Load local configuration
        local_config = self.load_local_bot_config(bot_dir)
        
        if not local_config["bot"]:
            return BotValidation(
                bot_name=bot_name,
                status="ERROR",
                differences=["Could not load local bot configuration"]
            )
        
        local_bot_name = local_config["bot"].get("name", bot_name)
        
        # Get deployed bots
        deployed_bots = self.list_deployed_bots()
        
        # Try to find deployed bot - check both local name and with prefix
        deployed_bot = None
        deployed_bot_name = None
        
        # First try exact match
        if local_bot_name in deployed_bots:
            deployed_bot = deployed_bots[local_bot_name]
            deployed_bot_name = deployed_bot.get("botName", local_bot_name)
        else:
            # Try to find with prefix pattern
            for deployed_name, bot_info in deployed_bots.items():
                # Check if deployed name matches pattern and ends with local name
                if deployed_name.endswith(local_bot_name) or local_bot_name in deployed_name:
                    deployed_bot = bot_info
                    deployed_bot_name = deployed_name
                    break
        
        if not deployed_bot:
            return BotValidation(
                bot_name=bot_name,
                status="MISSING",
                local_config=local_config,
                differences=[f"Bot '{local_bot_name}' not found in AWS"]
            )
        
        bot_id = deployed_bot["botId"]
        
        # Validate deployed bot name pattern (deployed names should have prefix)
        deployed_name_valid, deployed_name_error = self.validate_bot_name_pattern(deployed_bot_name)
        
        bot_validation = BotValidation(
            bot_name=bot_name,
            status="OK",
            bot_id=bot_id,
            local_config=local_config
        )
        
        # Add name validation issues if any
        if not deployed_name_valid:
            bot_validation.differences.append(deployed_name_error)
            bot_validation.status = "CONFIG_DIFF"
            print(f"    ✗ Deployed bot name pattern invalid: {deployed_name_error}")
        else:
            print(f"    ✓ Bot name pattern valid: {local_bot_name}")
        
        # Get bot details
        bot_details = self.get_bot_details(bot_id)
        bot_validation.deployed_config = bot_details
        
        # Check aliases
        if local_config.get("deploy", {}).get("createAlias"):
            expected_alias = local_config["deploy"].get("aliasName", "dev")
            aliases = self.list_bot_aliases(bot_id)
            
            if expected_alias not in aliases:
                bot_validation.differences.append(f"Alias '{expected_alias}' not found")
                bot_validation.status = "CONFIG_DIFF"
            else:
                bot_validation.alias_name = expected_alias
                bot_validation.alias_id = aliases[expected_alias].get("botAliasId", "")
                print(f"    ✓ Alias '{expected_alias}' found")
        
        # Check Bedrock KB references (only if KB ARNs provided or validation enabled)
        local_kb_arns = self.extract_bedrock_kb_references(local_config)
        if local_kb_arns:
            if self.validate_kb:
                for kb_arn in local_kb_arns:
                    if not self.verify_bedrock_kb(kb_arn):
                        bot_validation.bedrock_kb_issues.append(f"Bedrock KB not found or not in provided list: {kb_arn}")
                        print(f"    ✗ Bedrock KB missing/invalid: {kb_arn}")
                    else:
                        print(f"    ✓ Bedrock KB verified: {kb_arn}")
            else:
                print(f"    ⚠ Found {len(local_kb_arns)} Bedrock KB reference(s) (validation skipped - use --bedrock-kb-arn to validate)")
        
        # Validate locales and intents
        for locale_id, locale_config in local_config.get("locales", {}).items():
            print(f"    Checking locale: {locale_id}")
            
            # Get deployed intents
            deployed_intents = self.list_intents(bot_id, "DRAFT", locale_id)
            
            for intent_name, intent_config in locale_config.get("intents", {}).items():
                local_intent = intent_config.get("intent", {})
                local_intent_name = local_intent.get("name", intent_name)
                
                intent_validation = IntentValidation(
                    intent_name=local_intent_name,
                    status="OK",
                    local_config=local_intent
                )
                
                if local_intent_name not in deployed_intents:
                    intent_validation.status = "MISSING"
                    intent_validation.differences.append(f"Intent '{local_intent_name}' not found in deployed bot")
                    print(f"      ✗ Intent '{local_intent_name}' - MISSING")
                else:
                    deployed_intent_summary = deployed_intents[local_intent_name]
                    intent_id = deployed_intent_summary["intentId"]
                    
                    # Get deployed intent details
                    deployed_intent = self.get_intent_details(bot_id, "DRAFT", locale_id, intent_id)
                    intent_validation.deployed_config = deployed_intent
                    
                    # Compare utterances
                    if local_intent.get("sampleUtterances"):
                        deployed_utterances = deployed_intent.get("sampleUtterances", []) if deployed_intent else []
                        missing_utterances = self.compare_utterances(
                            local_intent.get("sampleUtterances", []),
                            deployed_utterances
                        )
                        if missing_utterances:
                            intent_validation.missing_utterances = missing_utterances
                            intent_validation.status = "UTTERANCE_DIFF"
                            intent_validation.differences.append(f"Missing utterances: {missing_utterances}")
                            print(f"      ⚠ Intent '{local_intent_name}' - {len(missing_utterances)} missing utterances")
                        else:
                            print(f"      ✓ Intent '{local_intent_name}' - OK")
                    else:
                        print(f"      ✓ Intent '{local_intent_name}' - OK (no utterances)")
                    
                    # Check slots
                    local_slots = intent_config.get("slots", {})
                    if local_slots:
                        deployed_slots = self.list_slots(bot_id, "DRAFT", locale_id, intent_id)
                        for slot_name, local_slot in local_slots.items():
                            slot_actual_name = local_slot.get("name", slot_name)
                            if slot_actual_name not in deployed_slots:
                                intent_validation.missing_slots.append(slot_actual_name)
                                intent_validation.status = "SLOT_MISSING"
                                intent_validation.differences.append(f"Slot '{slot_actual_name}' not found")
                                print(f"        ✗ Slot '{slot_actual_name}' - MISSING")
                            else:
                                print(f"        ✓ Slot '{slot_actual_name}' - OK")
                    
                    # Check for QnA intent with Bedrock KB (only if validation enabled)
                    if self.validate_kb:
                        qna_config = local_intent.get("qnAIntentConfiguration", {})
                        if qna_config:
                            data_source = qna_config.get("dataSourceConfiguration", {})
                            bedrock_config = data_source.get("bedrockKnowledgeStoreConfiguration", {})
                            if bedrock_config:
                                kb_arn = bedrock_config.get("bedrockKnowledgeBaseArn")
                                if kb_arn:
                                    if not self.verify_bedrock_kb(kb_arn):
                                        intent_validation.differences.append(f"Bedrock KB not found or not in provided list: {kb_arn}")
                                        intent_validation.status = "KB_MISSING"
                
                bot_validation.intents.append(intent_validation)
        
        # Update overall status
        if bot_validation.bedrock_kb_issues:
            bot_validation.status = "CONFIG_DIFF"
        
        for intent in bot_validation.intents:
            if intent.status != "OK":
                bot_validation.status = "CONFIG_DIFF"
                break
        
        return bot_validation

    def validate_all(self) -> List[BotValidation]:
        """Validate all Lex bots."""
        if not self.lexbots_path.exists():
            print(f"[ERROR] Lexbots path not found: {self.lexbots_path}")
            return []
        
        bot_dirs = [d for d in self.lexbots_path.iterdir() if d.is_dir()]
        
        print(f"\nFound {len(bot_dirs)} Lex bots to validate")
        print("="*60)
        
        # Process bots in parallel (limited parallelism to avoid API throttling)
        with ThreadPoolExecutor(max_workers=3) as executor:
            futures = {executor.submit(self.validate_bot, bot_dir): bot_dir 
                      for bot_dir in bot_dirs}
            
            for future in as_completed(futures):
                try:
                    result = future.result()
                    self.validation_results.append(result)
                except Exception as e:
                    bot_dir = futures[future]
                    print(f"[ERROR] Failed to validate {bot_dir.name}: {e}")
                    self.validation_results.append(BotValidation(
                        bot_name=bot_dir.name,
                        status="ERROR",
                        differences=[str(e)]
                    ))
        
        return self.validation_results

    def generate_report(self) -> Dict:
        """Generate a validation report."""
        report = {
            "generated_at": datetime.now().isoformat(),
            "summary": {
                "total_bots": len(self.validation_results),
                "ok": 0,
                "missing": 0,
                "config_diff": 0,
                "total_intents": 0,
                "intents_ok": 0,
                "intents_missing": 0,
                "intents_with_issues": 0,
                "bedrock_kb_issues": 0
            },
            "bots": []
        }
        
        for bot_val in self.validation_results:
            bot_report = {
                "name": bot_val.bot_name,
                "status": bot_val.status,
                "bot_id": bot_val.bot_id,
                "alias": bot_val.alias_name,
                "differences": bot_val.differences,
                "bedrock_kb_issues": bot_val.bedrock_kb_issues,
                "intents": {
                    "ok": [],
                    "missing": [],
                    "with_issues": []
                }
            }
            
            if bot_val.status == "OK":
                report["summary"]["ok"] += 1
            elif bot_val.status == "MISSING":
                report["summary"]["missing"] += 1
            else:
                report["summary"]["config_diff"] += 1
            
            report["summary"]["bedrock_kb_issues"] += len(bot_val.bedrock_kb_issues)
            
            for intent in bot_val.intents:
                report["summary"]["total_intents"] += 1
                intent_info = {
                    "name": intent.intent_name,
                    "status": intent.status,
                    "differences": intent.differences,
                    "missing_slots": intent.missing_slots,
                    "missing_utterances": intent.missing_utterances
                }
                
                if intent.status == "OK":
                    report["summary"]["intents_ok"] += 1
                    bot_report["intents"]["ok"].append(intent_info)
                elif intent.status == "MISSING":
                    report["summary"]["intents_missing"] += 1
                    bot_report["intents"]["missing"].append(intent_info)
                else:
                    report["summary"]["intents_with_issues"] += 1
                    bot_report["intents"]["with_issues"].append(intent_info)
            
            report["bots"].append(bot_report)
        
        return report

    def print_summary(self):
        """Print validation summary."""
        report = self.generate_report()
        
        print("\n" + "="*80)
        print("LEX BOTS VALIDATION SUMMARY")
        print("="*80)
        print(f"\nGenerated: {report['generated_at']}")
        print(f"\nTotal Bots: {report['summary']['total_bots']}")
        print(f"  ✓ OK: {report['summary']['ok']}")
        print(f"  ✗ Missing: {report['summary']['missing']}")
        print(f"  ⚠ Config Differences: {report['summary']['config_diff']}")
        print(f"\nTotal Intents: {report['summary']['total_intents']}")
        print(f"  ✓ OK: {report['summary']['intents_ok']}")
        print(f"  ✗ Missing: {report['summary']['intents_missing']}")
        print(f"  ⚠ With Issues: {report['summary']['intents_with_issues']}")
        print(f"\nBedrock KB Issues: {report['summary']['bedrock_kb_issues']}")
        
        for bot in report["bots"]:
            if bot["status"] != "OK" or bot["intents"]["missing"] or bot["intents"]["with_issues"] or bot["bedrock_kb_issues"]:
                print(f"\n--- Bot: {bot['name']} ({bot['status']}) ---")
                
                if bot["differences"]:
                    print("  Bot Differences:")
                    for diff in bot["differences"]:
                        print(f"    • {diff}")
                
                if bot["bedrock_kb_issues"]:
                    print("  Bedrock KB Issues:")
                    for issue in bot["bedrock_kb_issues"]:
                        print(f"    ✗ {issue}")
                
                if bot["intents"]["missing"]:
                    print("  Missing Intents:")
                    for intent in bot["intents"]["missing"]:
                        print(f"    ✗ {intent['name']}")
                
                if bot["intents"]["with_issues"]:
                    print("  Intents with Issues:")
                    for intent in bot["intents"]["with_issues"]:
                        print(f"    ⚠ {intent['name']}: {intent['status']}")
                        if intent["missing_slots"]:
                            print(f"      Missing slots: {intent['missing_slots']}")
                        if intent["missing_utterances"]:
                            print(f"      Missing utterances: {intent['missing_utterances'][:3]}...")
        
        return report


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Validate AWS Lex V2 bots against local definitions",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Validate with Bedrock KB ARNs
  python validate_lexbots.py --bedrock-kb-arn "arn:aws:bedrock:us-east-1:123456789:knowledge-base/KB123" "KB456"
  
  # Validate without KB validation (will skip KB checks)
  python validate_lexbots.py
  
  # Validate with multiple KB ARNs/IDs
  python validate_lexbots.py --bedrock-kb-arn "KB123" "KB456" "arn:aws:bedrock:us-east-1:123456789:knowledge-base/KB789"
        """
    )
    parser.add_argument(
        "--bedrock-kb-arn",
        type=str,
        nargs="+",
        help="Bedrock Knowledge Base ARNs or IDs to validate against (can provide multiple). "
             "If provided, KB references in bots will be validated against this list. "
             "If not provided, KB validation will be skipped."
    )
    parser.add_argument(
        "--region",
        type=str,
        default="us-east-1",
        help="AWS region (default: us-east-1)"
    )
    parser.add_argument(
        "--aws-profile",
        type=str,
        help="AWS profile to use for CLI commands"
    )
    parser.add_argument(
        "--account-id",
        type=str,
        help="AWS account ID (for validation/display purposes)"
    )
    parser.add_argument(
        "--resources-path",
        type=str,
        help="Path to resources directory (default: ../resources)"
    )
    
    args = parser.parse_args()
    
    # Get resources path
    script_dir = Path(__file__).parent
    if args.resources_path:
        resources_path = Path(args.resources_path)
    else:
        resources_path = script_dir.parent / "resources"
    
    if not resources_path.exists():
        print(f"[ERROR] Resources path not found: {resources_path}")
        sys.exit(1)
    
    # Parse Bedrock KB ARNs/IDs
    bedrock_kb_arns = args.bedrock_kb_arn if args.bedrock_kb_arn else []
    
    print("="*80)
    print("AWS LEX BOTS VALIDATION")
    print("="*80)
    print(f"\nResources Path: {resources_path}")
    print(f"Region: {args.region}")
    if args.aws_profile:
        print(f"AWS Profile: {args.aws_profile}")
    if args.account_id:
        print(f"Account ID: {args.account_id}")
    if bedrock_kb_arns:
        print(f"Bedrock KB ARNs/IDs provided: {len(bedrock_kb_arns)}")
        for kb_arn in bedrock_kb_arns:
            print(f"  {kb_arn}")
    else:
        print("No Bedrock KB ARNs provided - KB validation will be skipped")
    
    validator = LexBotValidator(
        str(resources_path),
        region=args.region,
        bedrock_kb_arns=bedrock_kb_arns,
        aws_profile=args.aws_profile,
        account_id=args.account_id
    )
    validator.validate_all()
    report = validator.print_summary()
    
    # Save report to file
    report_path = script_dir / "lexbots_validation_report.json"
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2, default=str, ensure_ascii=False)
    print(f"\n\nDetailed report saved to: {report_path}")


if __name__ == "__main__":
    main()

