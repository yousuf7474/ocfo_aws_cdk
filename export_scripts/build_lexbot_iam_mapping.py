import argparse
import json
import shutil
from pathlib import Path


def build_iam_mappings(profile: str = "ocfo_test", region: str = "us-east-1") -> None:
    """Scan lexbot_exports and build global IAM role mappings.

    For each bot folder in scripts/lexbot_exports:
    - Find its *_iam.json file.
    - Read the role information.
    - Create / update a per-role JSON file under scripts/lexbot_exports/iam_roles/<role_name>.json.
    - Build a global mapping of bot -> role and role -> bots.

    Outputs:
    - scripts/lexbot_exports/iam_roles/<role_name>.json
    - scripts/lexbot_exports/global_iam_mapping.json
    """

    scripts_dir = Path(__file__).resolve().parent
    # Check both old and new locations
    old_exports_dir = scripts_dir / "lexbot_exports"
    new_exports_dir = scripts_dir / "resources" / "lexbots"
    
    exports_dir = new_exports_dir if new_exports_dir.exists() else old_exports_dir
    roles_dir = exports_dir / "iam_roles"

    # Always start clean.
    if roles_dir.exists():
        shutil.rmtree(roles_dir, ignore_errors=True)
    roles_dir.mkdir(parents=True, exist_ok=True)

    bot_to_role: dict[str, dict] = {}
    role_to_bots: dict[str, dict] = {}

    if not exports_dir.exists():
        raise FileNotFoundError(f"Expected directory not found: {exports_dir}")

    # Iterate each bot export folder
    for bot_dir in sorted(p for p in exports_dir.iterdir() if p.is_dir()):
        # Skip the iam_roles folder if it already exists
        if bot_dir == roles_dir:
            continue
        
        # Skip expanded/ if it exists as a top-level directory
        if bot_dir.name == "expanded":
            continue

        # In new structure, IAM files might be in bot_dir root, not expanded/
        # Check both locations
        iam_files = list(bot_dir.glob("*_iam.json"))
        
        # Also check expanded/ subdirectory if it exists
        expanded_dir = bot_dir / "expanded"
        if expanded_dir.exists():
            iam_files.extend(expanded_dir.glob("*_iam.json"))
        if not iam_files:
            # No IAM export for this bot; skip it
            continue

        # If there are multiple, just take the first one deterministically
        iam_files.sort()
        iam_path = iam_files[0]

        with iam_path.open("r", encoding="utf-8") as f:
            iam_data = json.load(f)

        role_name = iam_data.get("roleName")
        if not role_name:
            # If we can't determine role name, skip this bot
            continue

        bot_name = bot_dir.name

        # Create / update per-role JSON file with the core IAM data
        role_filename = f"{role_name}.json"
        role_path = roles_dir / role_filename

        role_payload = {
            "roleArn": iam_data.get("roleArn"),
            "roleName": role_name,
            "role": iam_data.get("role"),
            "attachedPolicies": iam_data.get("attachedPolicies", []),
            "inlinePolicies": iam_data.get("inlinePolicies", []),
        }

        with role_path.open("w", encoding="utf-8") as rf:
            json.dump(role_payload, rf, indent=2)

        # Build mapping objects
        relative_role_path = str(role_path.relative_to(exports_dir))

        bot_to_role[bot_name] = {
            "roleName": role_name,
            "roleFile": relative_role_path,
        }

        role_entry = role_to_bots.setdefault(
            role_name,
            {
                "file": relative_role_path,
                "bots": [],
            },
        )
        if bot_name not in role_entry["bots"]:
            role_entry["bots"].append(bot_name)

    global_mapping = {
        "bots": bot_to_role,
        "roles": role_to_bots,
    }

    output_path = exports_dir / "global_iam_mapping.json"
    if output_path.exists():
        output_path.unlink()
    with output_path.open("w", encoding="utf-8") as out_f:
        json.dump(global_mapping, out_f, indent=2)

    print(f"Wrote global IAM mapping to {output_path}")
    print(f"Created/updated {len(role_to_bots)} role JSON file(s) under {roles_dir}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Build IAM role mapping files for Lex bot exports."
    )
    parser.add_argument(
        "--profile",
        default="ocfo_test",
        help="AWS profile (not used directly; for consistency across scripts)",
    )
    parser.add_argument(
        "--region",
        default="us-east-1",
        help="AWS region (not used directly; for consistency across scripts)",
    )
    args = parser.parse_args()
    build_iam_mappings(profile=args.profile, region=args.region)
