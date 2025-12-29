#!/usr/bin/env python3
"""
Script to extract ARNs and Lex bot IDs from all JSON files in the flows directory.
"""

import json
import os
import re
from pathlib import Path
from collections import defaultdict


def extract_arns_from_value(value, arns_set):
    """Recursively extract ARNs from any value (string, dict, list)."""
    if isinstance(value, str):
        # Match ARN pattern: arn:aws:service:region:account:resource
        arn_pattern = r'arn:aws:[^"\s]+'
        matches = re.findall(arn_pattern, value)
        arns_set.update(matches)
    elif isinstance(value, dict):
        for v in value.values():
            extract_arns_from_value(v, arns_set)
    elif isinstance(value, list):
        for item in value:
            extract_arns_from_value(item, arns_set)


def extract_lex_bot_ids_from_value(value, lex_bot_ids_set):
    """Recursively extract Lex bot IDs from various formats."""
    if isinstance(value, str):
        # Extract Lex bot ARNs
        lex_arn_pattern = r'arn:aws:lex:[^"\s]+'
        lex_matches = re.findall(lex_arn_pattern, value)
        lex_bot_ids_set.update(lex_matches)
    elif isinstance(value, dict):
        # Check for lexV2BotName
        if 'lexV2BotName' in value and value['lexV2BotName']:
            lex_bot_ids_set.add(value['lexV2BotName'])
        
        # Check for lexV2BotAliasName
        if 'lexV2BotAliasName' in value and value['lexV2BotAliasName']:
            lex_bot_ids_set.add(value['lexV2BotAliasName'])
        
        # Check for LexV2Bot.AliasArn
        if 'LexV2Bot' in value:
            lex_bot = value['LexV2Bot']
            if isinstance(lex_bot, dict):
                if 'AliasArn' in lex_bot:
                    alias_arn = lex_bot['AliasArn']
                    if isinstance(alias_arn, str):
                        # Could be an ARN or a reference
                        if alias_arn.startswith('arn:aws:lex:'):
                            lex_bot_ids_set.add(alias_arn)
                        elif alias_arn:  # Could be a bot name or alias name
                            lex_bot_ids_set.add(alias_arn)
                
                # Check for lexV2BotName in LexV2Bot
                if 'lexV2BotName' in lex_bot and lex_bot['lexV2BotName']:
                    lex_bot_ids_set.add(lex_bot['lexV2BotName'])
        
        # Recursively process nested dictionaries
        for v in value.values():
            extract_lex_bot_ids_from_value(v, lex_bot_ids_set)
    elif isinstance(value, list):
        for item in value:
            extract_lex_bot_ids_from_value(item, lex_bot_ids_set)


def process_json_file(file_path):
    """Process a single JSON file and extract ARNs and Lex bot IDs."""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        arns = set()
        lex_bot_ids = set()
        
        # Extract all ARNs
        extract_arns_from_value(data, arns)
        
        # Extract Lex bot IDs
        extract_lex_bot_ids_from_value(data, lex_bot_ids)
        
        return arns, lex_bot_ids
    except json.JSONDecodeError as e:
        print(f"Error parsing JSON file {file_path}: {e}")
        return set(), set()
    except Exception as e:
        print(f"Error processing file {file_path}: {e}")
        return set(), set()


def main():
    # Get the flows directory (assuming script is in scripts folder, flows is sibling)
    script_dir = Path(__file__).parent
    repo_root = script_dir.parent
    flows_dir = repo_root / 'flows'
    
    if not flows_dir.exists():
        print(f"Error: Flows directory not found at {flows_dir}")
        return
    
    # Collect all results
    all_arns = set()
    all_lex_bot_ids = set()
    file_results = []
    
    # Process all JSON files recursively
    json_files = list(flows_dir.rglob('*.json'))
    
    if not json_files:
        print(f"No JSON files found in {flows_dir}")
        return
    
    print(f"Found {len(json_files)} JSON file(s) to process...\n")
    
    for json_file in json_files:
        relative_path = json_file.relative_to(flows_dir)
        arns, lex_bot_ids = process_json_file(json_file)
        
        if arns or lex_bot_ids:
            file_results.append({
                'file': str(relative_path),
                'arns': arns,
                'lex_bot_ids': lex_bot_ids
            })
            all_arns.update(arns)
            all_lex_bot_ids.update(lex_bot_ids)
    
    # Print results
    print("=" * 80)
    print("EXTRACTION RESULTS")
    print("=" * 80)
    
    print(f"\nTotal unique ARNs found: {len(all_arns)}")
    print(f"Total unique Lex bot IDs found: {len(all_lex_bot_ids)}")
    
    # Print all ARNs
    print("\n" + "=" * 80)
    print("ALL ARNs:")
    print("=" * 80)
    if all_arns:
        for arn in sorted(all_arns):
            print(f"  {arn}")
    else:
        print("  No ARNs found.")
    
    # Print all Lex bot IDs
    print("\n" + "=" * 80)
    print("ALL LEX BOT IDs:")
    print("=" * 80)
    if all_lex_bot_ids:
        for bot_id in sorted(all_lex_bot_ids):
            print(f"  {bot_id}")
    else:
        print("  No Lex bot IDs found.")
    
    # Print per-file breakdown
    print("\n" + "=" * 80)
    print("PER-FILE BREAKDOWN:")
    print("=" * 80)
    for result in file_results:
        print(f"\nFile: {result['file']}")
        if result['arns']:
            print(f"  ARNs ({len(result['arns'])}):")
            for arn in sorted(result['arns']):
                print(f"    - {arn}")
        if result['lex_bot_ids']:
            print(f"  Lex Bot IDs ({len(result['lex_bot_ids'])}):")
            for bot_id in sorted(result['lex_bot_ids']):
                print(f"    - {bot_id}")
    
    # Save to files
    output_dir = script_dir / 'output'
    output_dir.mkdir(exist_ok=True)
    
    # Save ARNs
    arns_file = output_dir / 'arns.txt'
    with open(arns_file, 'w', encoding='utf-8') as f:
        for arn in sorted(all_arns):
            f.write(f"{arn}\n")
    print(f"\nARNs saved to: {arns_file}")
    
    # Save Lex bot IDs
    lex_bots_file = output_dir / 'lex_bot_ids.txt'
    with open(lex_bots_file, 'w', encoding='utf-8') as f:
        for bot_id in sorted(all_lex_bot_ids):
            f.write(f"{bot_id}\n")
    print(f"Lex bot IDs saved to: {lex_bots_file}")
    
    # Save detailed JSON report
    report_file = output_dir / 'extraction_report.json'
    report_data = {
        'summary': {
            'total_arns': len(all_arns),
            'total_lex_bot_ids': len(all_lex_bot_ids),
            'files_processed': len(json_files)
        },
        'all_arns': sorted(list(all_arns)),
        'all_lex_bot_ids': sorted(list(all_lex_bot_ids)),
        'file_details': [
            {
                'file': r['file'],
                'arns': sorted(list(r['arns'])),
                'lex_bot_ids': sorted(list(r['lex_bot_ids']))
            }
            for r in file_results
        ]
    }
    with open(report_file, 'w', encoding='utf-8') as f:
        json.dump(report_data, f, indent=2)
    print(f"Detailed report saved to: {report_file}")


if __name__ == '__main__':
    main()

