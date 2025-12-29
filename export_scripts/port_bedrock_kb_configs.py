#!/usr/bin/env python
"""Port (export/import) AWS Bedrock Knowledge Base configs.

This script is designed to help migrate/replicate Bedrock Knowledge Bases (KBs)
across environments by exporting:
- Knowledge Base configuration (GetKnowledgeBase)
- Data Sources (ListDataSources/GetDataSource)
- Referenced IAM roles + attached/inline policy documents
- S3 bucket "integration" settings for S3 data sources (policy, encryption, etc.)

It uses boto3 only (no AWS CLI required).

Typical usage (PowerShell):
  python .\scripts\port_bedrock_kb_configs.py export --profile <profile> --region us-east-1 --out .\scripts\output\bedrock_kb_bundle.json

Notes:
- Import is best-effort. Storage backends (OpenSearch Serverless, etc.) must
  already exist and may need environment-specific overrides.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import boto3
from botocore.exceptions import BotoCoreError, ClientError


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def safe_filename(name: str) -> str:
    # Replace characters not allowed in Windows file names
    return "".join("_" if c in "\\/:*?\"<>|" else c for c in name)


def _json_dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, default=str)


def _parse_bucket_name_from_arn(bucket_arn: str) -> Optional[str]:
    # Expected: arn:aws:s3:::bucket-name
    if not bucket_arn:
        return None
    parts = bucket_arn.split(":")
    if len(parts) < 6:
        return None
    # Resource part: "bucket-name" (for bucket ARN) or "bucket-name/key" (for object ARN)
    resource = parts[5]
    if resource.startswith("//"):
        resource = resource[2:]
    # Some callers might pass arn:aws:s3:::bucket/key
    bucket = resource.split("/")[0]
    return bucket or None


def _best_effort(callable_, *args, **kwargs) -> Tuple[Optional[dict], Optional[str]]:
    try:
        return callable_(*args, **kwargs), None
    except (BotoCoreError, ClientError) as e:
        return None, str(e)


@dataclass
class ExportOptions:
    include_iam: bool
    include_s3: bool
    include_s3_bucket_details: bool
    kb_ids: Optional[Set[str]]


def _get_account_id(sts_client) -> Optional[str]:
    resp, err = _best_effort(sts_client.get_caller_identity)
    if err or not resp:
        return None
    return resp.get("Account")


def export_iam_role_and_policies(iam_client, role_arn: str) -> dict:
    """Return a portable representation of an IAM role and its policies."""
    role_arn = role_arn or ""
    role_name = role_arn.split("/")[-1] if "/" in role_arn else role_arn

    out: dict = {
        "roleArn": role_arn,
        "roleName": role_name,
        "role": None,
        "attachedPolicies": [],
        "inlinePolicies": [],
        "errors": [],
    }

    if not role_arn or not role_name:
        out["errors"].append("No roleArn provided")
        return out

    role_resp, err = _best_effort(iam_client.get_role, RoleName=role_name)
    if err or not role_resp:
        out["errors"].append(f"get_role failed: {err}")
        return out

    # get_role includes AssumeRolePolicyDocument as a decoded dict
    out["role"] = role_resp.get("Role")

    # Attached managed policies
    attached: List[dict] = []
    marker = None
    while True:
        kwargs = {"RoleName": role_name}
        if marker:
            kwargs["Marker"] = marker
        resp, err = _best_effort(iam_client.list_attached_role_policies, **kwargs)
        if err or not resp:
            out["errors"].append(f"list_attached_role_policies failed: {err}")
            break
        attached.extend(resp.get("AttachedPolicies", []))
        if not resp.get("IsTruncated"):
            break
        marker = resp.get("Marker")

    for ap in attached:
        policy_arn = ap.get("PolicyArn")
        if not policy_arn:
            continue

        policy_meta, meta_err = _best_effort(iam_client.get_policy, PolicyArn=policy_arn)
        if meta_err or not policy_meta:
            out["attachedPolicies"].append(
                {
                    "summary": ap,
                    "metadata": None,
                    "document": None,
                    "error": f"get_policy failed: {meta_err}",
                }
            )
            continue

        default_version_id = (policy_meta.get("Policy") or {}).get("DefaultVersionId")
        version_doc = None
        version_err = None
        if default_version_id:
            version, version_err = _best_effort(
                iam_client.get_policy_version,
                PolicyArn=policy_arn,
                VersionId=default_version_id,
            )
            if version and not version_err:
                version_doc = (version.get("PolicyVersion") or {}).get("Document")

        out["attachedPolicies"].append(
            {
                "summary": ap,
                "metadata": policy_meta.get("Policy"),
                "document": version_doc,
                "error": version_err,
            }
        )

    # Inline policies
    inline_policy_names: List[str] = []
    marker = None
    while True:
        kwargs = {"RoleName": role_name}
        if marker:
            kwargs["Marker"] = marker
        resp, err = _best_effort(iam_client.list_role_policies, **kwargs)
        if err or not resp:
            out["errors"].append(f"list_role_policies failed: {err}")
            break
        inline_policy_names.extend(resp.get("PolicyNames", []))
        if not resp.get("IsTruncated"):
            break
        marker = resp.get("Marker")

    for policy_name in inline_policy_names:
        inline, err = _best_effort(iam_client.get_role_policy, RoleName=role_name, PolicyName=policy_name)
        if err or not inline:
            out["inlinePolicies"].append({"PolicyName": policy_name, "Document": None, "error": err})
            continue
        out["inlinePolicies"].append(
            {
                "PolicyName": policy_name,
                "Document": inline.get("PolicyDocument"),
                "error": None,
            }
        )

    return out


def export_s3_bucket_details(s3_client, bucket_name: str) -> dict:
    """Best-effort export of S3 bucket settings that commonly matter for integrations."""
    out: dict = {
        "bucket": bucket_name,
        "location": None,
        "policy": None,
        "publicAccessBlock": None,
        "encryption": None,
        "versioning": None,
        "notification": None,
        "lifecycle": None,
        "errors": [],
    }

    if not bucket_name:
        out["errors"].append("No bucket name")
        return out

    # Location
    resp, err = _best_effort(s3_client.get_bucket_location, Bucket=bucket_name)
    if err:
        out["errors"].append(f"get_bucket_location: {err}")
    else:
        out["location"] = resp

    # Policy
    resp, err = _best_effort(s3_client.get_bucket_policy, Bucket=bucket_name)
    if err:
        # Commonly fails if no policy; keep error but do not treat as fatal.
        out["errors"].append(f"get_bucket_policy: {err}")
    else:
        out["policy"] = resp

    # Public access block
    resp, err = _best_effort(s3_client.get_public_access_block, Bucket=bucket_name)
    if err:
        out["errors"].append(f"get_public_access_block: {err}")
    else:
        out["publicAccessBlock"] = resp

    # Default encryption
    resp, err = _best_effort(s3_client.get_bucket_encryption, Bucket=bucket_name)
    if err:
        out["errors"].append(f"get_bucket_encryption: {err}")
    else:
        out["encryption"] = resp

    # Versioning
    resp, err = _best_effort(s3_client.get_bucket_versioning, Bucket=bucket_name)
    if err:
        out["errors"].append(f"get_bucket_versioning: {err}")
    else:
        out["versioning"] = resp

    # Notifications (sometimes used for ingestion pipelines)
    resp, err = _best_effort(s3_client.get_bucket_notification_configuration, Bucket=bucket_name)
    if err:
        out["errors"].append(f"get_bucket_notification_configuration: {err}")
    else:
        out["notification"] = resp

    # Lifecycle (optional)
    resp, err = _best_effort(s3_client.get_bucket_lifecycle_configuration, Bucket=bucket_name)
    if err:
        out["errors"].append(f"get_bucket_lifecycle_configuration: {err}")
    else:
        out["lifecycle"] = resp

    return out


def _iter_pages(paginator, **kwargs) -> Iterable[dict]:
    for page in paginator.paginate(**kwargs):
        yield page


def export_bedrock_kb_bundle(session: boto3.Session, region: str, opts: ExportOptions) -> dict:
    bedrock_agent = session.client("bedrock-agent", region_name=region)
    iam = session.client("iam")
    s3 = session.client("s3", region_name=region)
    sts = session.client("sts")

    account_id = _get_account_id(sts)

    bundle: dict = {
        "exportedAt": _utc_now_iso(),
        "region": region,
        "accountId": account_id,
        "knowledgeBases": [],
        "errors": [],
    }

    # List KBs
    try:
        paginator = bedrock_agent.get_paginator("list_knowledge_bases")
    except Exception as e:  # pragma: no cover
        raise RuntimeError(
            "Unable to get paginator for list_knowledge_bases. "
            "Ensure boto3/botocore is up to date and the service is available in this region. "
            f"Original error: {e}"
        )

    for page in _iter_pages(paginator, maxResults=100):
        for summary in page.get("knowledgeBaseSummaries", []):
            kb_id = summary.get("knowledgeBaseId")
            if not kb_id:
                continue
            if opts.kb_ids and kb_id not in opts.kb_ids:
                continue

            kb_out: dict = {
                "summary": summary,
                "knowledgeBase": None,
                "tags": None,
                "dataSources": [],
                "iam": None,
                "s3": {"buckets": [], "byBucket": {}},
                "errors": [],
            }

            # Get KB
            kb_resp, err = _best_effort(bedrock_agent.get_knowledge_base, knowledgeBaseId=kb_id)
            if err or not kb_resp:
                kb_out["errors"].append(f"get_knowledge_base failed: {err}")
                bundle["knowledgeBases"].append(kb_out)
                continue

            kb_out["knowledgeBase"] = kb_resp.get("knowledgeBase")

            # Tags
            kb_arn = (kb_out["knowledgeBase"] or {}).get("knowledgeBaseArn")
            if kb_arn:
                tags_resp, tags_err = _best_effort(bedrock_agent.list_tags_for_resource, resourceArn=kb_arn)
                if tags_err:
                    kb_out["errors"].append(f"list_tags_for_resource failed: {tags_err}")
                else:
                    kb_out["tags"] = tags_resp

            # Data sources
            ds_paginator = bedrock_agent.get_paginator("list_data_sources")
            ds_summaries: List[dict] = []
            for ds_page in _iter_pages(ds_paginator, knowledgeBaseId=kb_id, maxResults=100):
                ds_summaries.extend(ds_page.get("dataSourceSummaries", []))

            bucket_names: Set[str] = set()
            for ds_summary in ds_summaries:
                ds_id = ds_summary.get("dataSourceId")
                if not ds_id:
                    continue

                ds_resp, ds_err = _best_effort(
                    bedrock_agent.get_data_source,
                    knowledgeBaseId=kb_id,
                    dataSourceId=ds_id,
                )
                if ds_err or not ds_resp:
                    kb_out["dataSources"].append({"summary": ds_summary, "dataSource": None, "error": ds_err})
                    continue

                ds = ds_resp.get("dataSource") or {}
                kb_out["dataSources"].append({"summary": ds_summary, "dataSource": ds, "error": None})

                # Collect S3 buckets referenced by S3 data sources
                if opts.include_s3:
                    ds_cfg = ds.get("dataSourceConfiguration") or {}
                    s3_cfg = ds_cfg.get("s3Configuration") or {}
                    bucket_arn = s3_cfg.get("bucketArn")
                    bucket_name = _parse_bucket_name_from_arn(bucket_arn) if bucket_arn else None
                    if bucket_name:
                        bucket_names.add(bucket_name)

            kb_out["s3"]["buckets"] = sorted(bucket_names)

            # IAM role + policies
            if opts.include_iam:
                role_arn = (kb_out["knowledgeBase"] or {}).get("roleArn")
                if role_arn:
                    kb_out["iam"] = export_iam_role_and_policies(iam, role_arn)
                else:
                    kb_out["iam"] = {"roleArn": None, "errors": ["No roleArn found on knowledgeBase"]}

            # S3 bucket details
            if opts.include_s3 and opts.include_s3_bucket_details:
                for bucket in sorted(bucket_names):
                    kb_out["s3"]["byBucket"][bucket] = export_s3_bucket_details(s3, bucket)

            bundle["knowledgeBases"].append(kb_out)

    return bundle


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _ensure_role(iam_client, role_export: dict, dry_run: bool) -> str:
    """Create/update a role based on export. Returns Role ARN."""
    role_arn = role_export.get("roleArn")
    role = role_export.get("role") or {}
    role_name = role.get("RoleName") or (role_arn.split("/")[-1] if role_arn else None)
    if not role_name:
        raise ValueError("Role export missing RoleName")

    assume_doc = role.get("AssumeRolePolicyDocument")
    if assume_doc is None:
        raise ValueError(f"Role export missing AssumeRolePolicyDocument for {role_name}")

    # Check existence
    exists_resp, _ = _best_effort(iam_client.get_role, RoleName=role_name)
    if exists_resp and (exists_resp.get("Role") or {}).get("Arn"):
        if dry_run:
            return exists_resp["Role"]["Arn"]
        # Always update trust to match export
        iam_client.update_assume_role_policy(RoleName=role_name, PolicyDocument=json.dumps(assume_doc))
        return exists_resp["Role"]["Arn"]

    if dry_run:
        # Return a best-effort expected ARN format
        acct = "<account-id>"
        return f"arn:aws:iam::{acct}:role/{role_name}"

    create_kwargs: dict = {
        "RoleName": role_name,
        "AssumeRolePolicyDocument": json.dumps(assume_doc),
    }
    desc = role.get("Description")
    if desc:
        create_kwargs["Description"] = desc

    created = iam_client.create_role(**create_kwargs)
    return (created.get("Role") or {}).get("Arn") or role_arn or role_name


def _find_or_create_customer_managed_policy(iam_client, policy_meta: dict, policy_doc: dict, dry_run: bool) -> str:
    """Return policy ARN for a customer-managed policy by name/path, creating if needed."""
    policy_name = policy_meta.get("PolicyName")
    if not policy_name:
        raise ValueError("Policy metadata missing PolicyName")

    # Try to find by listing local policies (best-effort).
    marker = None
    while True:
        kwargs = {"Scope": "Local"}
        if marker:
            kwargs["Marker"] = marker
        resp, err = _best_effort(iam_client.list_policies, **kwargs)
        if err or not resp:
            break
        for p in resp.get("Policies", []):
            if p.get("PolicyName") == policy_name:
                return p.get("Arn")
        if not resp.get("IsTruncated"):
            break
        marker = resp.get("Marker")

    if dry_run:
        acct = "<account-id>"
        return f"arn:aws:iam::{acct}:policy/{policy_name}"

    created = iam_client.create_policy(
        PolicyName=policy_name,
        PolicyDocument=json.dumps(policy_doc),
        Path=policy_meta.get("Path", "/"),
        Description=policy_meta.get("Description") or "",
    )
    return (created.get("Policy") or {}).get("Arn")


def _attach_role_policies(iam_client, role_name: str, role_export: dict, dry_run: bool) -> None:
    # Attached managed policies
    for ap in role_export.get("attachedPolicies", []):
        meta = ap.get("metadata") or {}
        doc = ap.get("document")
        summary = ap.get("summary") or {}

        policy_arn = summary.get("PolicyArn") or meta.get("Arn")
        if not policy_arn:
            continue

        is_aws_managed = policy_arn.startswith("arn:aws:iam::aws:policy/")
        if not is_aws_managed:
            if not doc:
                # If we don't have the doc, we can't safely recreate the policy.
                # Skip; user can attach manually.
                continue
            policy_arn = _find_or_create_customer_managed_policy(iam_client, meta, doc, dry_run=dry_run)

        if dry_run:
            continue
        try:
            iam_client.attach_role_policy(RoleName=role_name, PolicyArn=policy_arn)
        except (BotoCoreError, ClientError):
            # Idempotency: attaching an already attached policy is fine to ignore.
            pass

    # Inline policies
    for ip in role_export.get("inlinePolicies", []):
        policy_name = ip.get("PolicyName")
        doc = ip.get("Document")
        if not policy_name or not doc:
            continue
        if dry_run:
            continue
        iam_client.put_role_policy(RoleName=role_name, PolicyName=policy_name, PolicyDocument=json.dumps(doc))


def import_bedrock_kb_bundle(session: boto3.Session, region: str, bundle: dict, dry_run: bool) -> dict:
    """Best-effort import. Returns an action report."""
    bedrock_agent = session.client("bedrock-agent", region_name=region)
    iam = session.client("iam")

    report: dict = {
        "importedAt": _utc_now_iso(),
        "region": region,
        "dryRun": dry_run,
        "knowledgeBases": [],
        "errors": [],
    }

    for kb in bundle.get("knowledgeBases", []):
        kb_def = (kb.get("knowledgeBase") or {})
        kb_name = kb_def.get("name") or (kb.get("summary") or {}).get("name")
        kb_out: dict = {"name": kb_name, "actions": [], "errors": []}

        # Ensure IAM role first (if present)
        role_export = kb.get("iam")
        role_arn_for_kb = kb_def.get("roleArn")
        role_name_for_kb = None
        if role_export and role_export.get("role"):
            try:
                ensured_role_arn = _ensure_role(iam, role_export, dry_run=dry_run)
                role_name_for_kb = (role_export.get("role") or {}).get("RoleName")
                if role_name_for_kb:
                    _attach_role_policies(iam, role_name_for_kb, role_export, dry_run=dry_run)
                role_arn_for_kb = ensured_role_arn
                kb_out["actions"].append({"ensureRole": ensured_role_arn})
            except Exception as e:
                kb_out["errors"].append(f"IAM import failed: {e}")

        # Create KB (best-effort): only if we have the required config
        kb_config = kb_def.get("knowledgeBaseConfiguration")
        storage_config = kb_def.get("storageConfiguration")
        if not kb_name or not kb_config or not storage_config or not role_arn_for_kb:
            kb_out["actions"].append(
                {
                    "skipCreateKnowledgeBase": "Missing required fields (name/knowledgeBaseConfiguration/storageConfiguration/roleArn).",
                }
            )
            report["knowledgeBases"].append(kb_out)
            continue

        create_payload: dict = {
            "name": kb_name,
            "roleArn": role_arn_for_kb,
            "knowledgeBaseConfiguration": kb_config,
            "storageConfiguration": storage_config,
        }
        desc = kb_def.get("description")
        if desc:
            create_payload["description"] = desc

        if dry_run:
            kb_out["actions"].append({"createKnowledgeBase": create_payload})
            report["knowledgeBases"].append(kb_out)
            continue

        # Try to create; if it already exists by name, Bedrock doesn't provide "get by name",
        # so we just attempt and report the error.
        resp, err = _best_effort(bedrock_agent.create_knowledge_base, **create_payload)
        if err:
            kb_out["errors"].append(f"create_knowledge_base failed: {err}")
        else:
            kb_out["actions"].append({"createdKnowledgeBase": resp})

        report["knowledgeBases"].append(kb_out)

    return report


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Export/import Bedrock Knowledge Base configs + IAM + S3 integrations")
    sub = p.add_subparsers(dest="command", required=True)

    exp = sub.add_parser("export", help="Export KB configs, roles/policies, and S3 integration details")
    exp.add_argument("--profile", default=None, help="AWS profile name (optional)")
    exp.add_argument("--region", required=True, help="AWS region, e.g. us-east-1")
    exp.add_argument(
        "--out",
        default=None,
        help="Output JSON path (defaults to scripts/output/bedrock_kb_bundle_<timestamp>.json)",
    )
    exp.add_argument(
        "--kb-id",
        action="append",
        dest="kb_ids",
        default=None,
        help="Knowledge Base ID filter (repeatable)",
    )
    exp.add_argument("--no-iam", action="store_true", help="Skip exporting IAM role/policies")
    exp.add_argument("--no-s3", action="store_true", help="Skip exporting S3 integrations")
    exp.add_argument(
        "--no-s3-bucket-details",
        action="store_true",
        help="Do not query S3 bucket settings (still exports which buckets are referenced)",
    )

    imp = sub.add_parser("import", help="Best-effort import (recreate roles/policies and KBs)")
    imp.add_argument("--profile", default=None, help="AWS profile name (optional)")
    imp.add_argument("--region", required=True, help="AWS region, e.g. us-east-1")
    imp.add_argument("--in", dest="inp", required=True, help="Input bundle JSON path")
    imp.add_argument("--out", default=None, help="Output report JSON path")
    imp.add_argument("--dry-run", action="store_true", help="Do not create/update resources")

    return p


def main() -> int:
    args = _build_parser().parse_args()

    script_dir = Path(__file__).resolve().parent
    default_out_dir = script_dir / "output"

    session = boto3.Session(profile_name=args.profile) if getattr(args, "profile", None) else boto3.Session()

    if args.command == "export":
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out_path = Path(args.out) if args.out else (default_out_dir / f"bedrock_kb_bundle_{ts}.json")

        kb_ids = set(args.kb_ids) if args.kb_ids else None
        opts = ExportOptions(
            include_iam=not args.no_iam,
            include_s3=not args.no_s3,
            include_s3_bucket_details=not args.no_s3_bucket_details,
            kb_ids=kb_ids,
        )

        bundle = export_bedrock_kb_bundle(session=session, region=args.region, opts=opts)
        _json_dump(out_path, bundle)
        print(f"Wrote export bundle: {out_path}")
        return 0

    if args.command == "import":
        inp = Path(args.inp)
        out_path = Path(args.out) if args.out else (default_out_dir / f"bedrock_kb_import_report_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json")
        bundle = _load_json(inp)
        report = import_bedrock_kb_bundle(session=session, region=args.region, bundle=bundle, dry_run=args.dry_run)
        _json_dump(out_path, report)
        print(f"Wrote import report: {out_path}")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())



