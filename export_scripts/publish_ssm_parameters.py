"""Publish SSM parameters from arn_ssm_mappings.json.

Reads `scripts/output/arn_ssm_mappings.json` and writes each ARN to the
corresponding SSM parameter path. AWS region and profile are configurable via
CLI flags.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Dict

import boto3
from botocore.exceptions import BotoCoreError, ClientError


def load_mapping(mapping_path: Path) -> Dict[str, str]:
    if not mapping_path.is_file():
        raise FileNotFoundError(f"Mapping file not found: {mapping_path}")

    with mapping_path.open("r", encoding="utf-8") as f:
        payload = json.load(f)

    mapping = payload.get("arn_to_ssm_parameter")
    if not isinstance(mapping, dict) or not mapping:
        raise ValueError("Mapping file missing 'arn_to_ssm_parameter' data")

    return mapping


def publish_parameters(ssm_client, mapping: Dict[str, str]) -> None:
    for arn, param_name in mapping.items():
        try:
            ssm_client.put_parameter(
                Name=param_name,
                Value=arn,
                Type="String",
                Overwrite=True,
            )
            print(f"✔ Set {param_name}")
        except (ClientError, BotoCoreError) as exc:
            print(f"✖ Failed {param_name}: {exc}", file=sys.stderr)


def delete_parameters(ssm_client, mapping: Dict[str, str]) -> None:
    for _, param_name in mapping.items():
        try:
            ssm_client.delete_parameter(Name=param_name)
            print(f"✔ Deleted {param_name}")
        except (ClientError, BotoCoreError) as exc:
            print(f"✖ Failed delete {param_name}: {exc}", file=sys.stderr)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Publish ARN to SSM parameter mappings."
    )
    parser.add_argument(
        "--mapping-file",
        default=Path("scripts/output/arn_ssm_mappings.json"),
        type=Path,
        help="Path to ARN->SSM mapping JSON file.",
    )
    parser.add_argument(
        "--aws-region",
        default="us-east-1",
        help="AWS region to use.",
    )
    parser.add_argument(
        "--aws-profile",
        default="scai_stage",
        help="AWS profile to use.",
    )
    parser.add_argument(
        "--delete",
        dest="delete",
        action="store_true",
        help="If set, delete the mapped SSM parameters instead of writing them.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    try:
        mapping = load_mapping(args.mapping_file)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error loading mapping file: {exc}", file=sys.stderr)
        return 1

    session = boto3.Session(
        profile_name=args.aws_profile,
        region_name=args.aws_region,
    )
    ssm_client = session.client("ssm")

    if args.delete:
        delete_parameters(ssm_client, mapping)
    else:
        publish_parameters(ssm_client, mapping)
    return 0


if __name__ == "__main__":
    sys.exit(main())



