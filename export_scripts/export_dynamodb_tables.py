import argparse
import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

import boto3
from botocore.exceptions import BotoCoreError, ClientError


def get_dynamodb_client(profile: str, region: str):
    """
    Create a boto3 DynamoDB client for the given profile and region.
    """
    session = boto3.Session(profile_name=profile, region_name=region)
    return session.client("dynamodb")


def list_all_tables(dynamodb_client) -> List[str]:
    """
    Return a list of all DynamoDB table names in the current region/account.
    """
    tables: List[str] = []
    exclusive_start_table_name: Optional[str] = None

    while True:
        kwargs: Dict[str, Any] = {}
        if exclusive_start_table_name:
            kwargs["ExclusiveStartTableName"] = exclusive_start_table_name

        resp = dynamodb_client.list_tables(**kwargs)
        tables.extend(resp.get("TableNames", []))

        exclusive_start_table_name = resp.get("LastEvaluatedTableName")
        if not exclusive_start_table_name:
            break

    return tables


def export_table(dynamodb_client, table_name: str, output_dir: Path) -> None:
    """
    Export a single DynamoDB table's schema to a JSON file.

    The output file will be:
      <output_dir>/<table_name>.json

    with the structure:
      {
        "TableDescription": {...}
      }
    """
    print(f"Exporting table: {table_name}")

    # Describe table (schema, capacity, etc.)
    try:
        desc_resp = dynamodb_client.describe_table(TableName=table_name)
        table_description = desc_resp.get("Table", {})
    except (ClientError, BotoCoreError) as e:
        print(f"  Failed to describe table '{table_name}': {e}")
        table_description = {"error": str(e)}

    data = {
        "TableDescription": table_description,
    }

    output_file = output_dir / f"{table_name}.json"
    with output_file.open("w", encoding="utf-8") as f:
        # Use default=str to handle Decimal and other non-JSON-native types
        json.dump(data, f, indent=2, default=str)

    print(f"  Saved export to: {output_file}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Export all DynamoDB tables (schema + items) in a given "
            "AWS account/region to JSON files using boto3."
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
            "<script_dir>/dynamodb_exports"
        ),
    )

    args = parser.parse_args()
    profile: str = args.profile
    region: str = args.region

    script_dir = Path(__file__).resolve().parent
    if args.output_dir:
        base_output_dir = Path(args.output_dir).expanduser().resolve()
    else:
        base_output_dir = script_dir / "dynamodb_exports"

    if base_output_dir.exists():
        shutil.rmtree(base_output_dir, ignore_errors=True)
    base_output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Using AWS profile '{profile}' in region '{region}'.")
    print(f"Export directory: {base_output_dir}")

    try:
        dynamodb_client = get_dynamodb_client(profile, region)
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"Failed to create DynamoDB client: {e}")

    try:
        tables = list_all_tables(dynamodb_client)
    except (ClientError, BotoCoreError) as e:
        raise SystemExit(f"Failed to list DynamoDB tables: {e}")

    if not tables:
        print("No DynamoDB tables found in this region/account.")
        return

    print(f"Found {len(tables)} table(s).")

    for table_name in tables:
        print()
        export_table(dynamodb_client, table_name, base_output_dir)

    print("\nDynamoDB export complete.")


if __name__ == "__main__":
    main()

