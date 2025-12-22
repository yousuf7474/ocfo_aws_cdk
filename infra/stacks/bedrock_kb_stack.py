from __future__ import annotations

import os
from typing import Any, Dict, Sequence, cast

import aws_cdk as cdk
from aws_cdk import (
    RemovalPolicy,
    Stack,
    aws_bedrock as bedrock,
    aws_iam as iam,
    aws_kms as kms,
    aws_s3 as s3,
    aws_ssm as ssm,
)

try:
    from config.domain_resources import KnowledgeBaseSpec
except ImportError:  # pragma: no cover - fallback for package import
    from infra.config.domain_resources import KnowledgeBaseSpec  # type: ignore
try:
    from ..utils.naming import dns_compliant_name, hyphenated_identifier
except ImportError:  # pragma: no cover - fallback when running as script
    from utils.naming import dns_compliant_name, hyphenated_identifier  # type: ignore


class BedrockKnowledgeBaseStack(Stack):
    """
    Provisions the Bedrock knowledge bases (and their backing storage/resources)
    that Lex bots reference.
    """

    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        use_kms: bool,
        s3_kms_key_arn: str,
        default_kms_key_arn: str,
        knowledge_base_specs: Sequence[KnowledgeBaseSpec],
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.knowledge_base_arns_by_slug: Dict[str, str] = {}

        if not knowledge_base_specs:
            return

        bucket_name = dns_compliant_name(project, environment_name, "bedrock-kb", self.account, self.region)
        if use_kms:
            key = kms.Key.from_key_arn(self, "KbBucketKmsKey", s3_kms_key_arn)
            encryption = s3.BucketEncryption.KMS
            encryption_key = key
        else:
            encryption = s3.BucketEncryption.S3_MANAGED
            encryption_key = None

        bucket_kwargs: dict = {
            "bucket_name": bucket_name,
            "encryption": encryption,
            "block_public_access": s3.BlockPublicAccess.BLOCK_ALL,
            "enforce_ssl": True,
            "versioned": True,
            "removal_policy": RemovalPolicy.RETAIN,
            "auto_delete_objects": False,
        }
        if encryption_key:
            bucket_kwargs["encryption_key"] = encryption_key

        document_bucket = s3.Bucket(self, "KnowledgeBaseDocuments", **bucket_kwargs)
        ssm.StringParameter(
            self,
            "KnowledgeBaseBucketNameParam",
            parameter_name=f"/connect/{project}/{environment_name}/bedrock/kb/bucket",
            string_value=document_bucket.bucket_name,
        )

        vector_bucket_arn = document_bucket.bucket_arn

        env_prefix = f"{project}-{environment_name}".replace("-", "_").upper()
        index_arn_env = os.getenv(f"{env_prefix}_KB_INDEX_ARN", "").strip()
        index_name_env = os.getenv(f"{env_prefix}_KB_INDEX_NAME", "").strip()

        index_arn_param = f"/connect/{project}/{environment_name}/bedrock/kb/index/arn"
        index_name_param = f"/connect/{project}/{environment_name}/bedrock/kb/index/name"
        index_arn_ssm = ssm.StringParameter.value_for_string_parameter(self, index_arn_param)
        index_name_ssm = ssm.StringParameter.value_for_string_parameter(self, index_name_param)

        for spec in knowledge_base_specs:
            kb_name = hyphenated_identifier(f"{project}-{environment_name}-{spec.slug}", fallback="bedrock-kb")
            role_name = self._build_kb_role_name(project, environment_name, spec.slug)
            role = iam.Role(
                self,
                f"{spec.slug.capitalize()}KbRole",
                role_name=role_name,
                assumed_by=iam.ServicePrincipal("bedrock.amazonaws.com"),
                description=f"Execution role for Bedrock knowledge base {kb_name}",
            )

            s3_resources = [
                document_bucket.bucket_arn,
                document_bucket.arn_for_objects(f"{spec.source_prefix}/*"),
            ]
            role.add_to_policy(
                iam.PolicyStatement(
                    actions=[
                        "s3:GetObject",
                        "s3:ListBucket",
                        "s3:GetBucketLocation",
                        "s3:GetObjectVersion",
                    ],
                    resources=s3_resources,
                )
            )
            role.add_to_policy(
                iam.PolicyStatement(
                    actions=[
                        "bedrock:StartIngestionJob",
                        "bedrock:GetIngestionJob",
                        "bedrock:CreateDataSource",
                        "bedrock:GetDataSource",
                        "bedrock:ListDataSources",
                        "bedrock:UpdateDataSource",
                        "bedrock:DeleteDataSource",
                        "bedrock:InvokeModel",
                    ],
                    resources=["*"],
                )
            )
            if use_kms and encryption_key is not None:
                role.add_to_policy(
                    iam.PolicyStatement(
                        actions=[
                            "kms:CreateGrant",
                            "kms:Decrypt",
                            "kms:DescribeKey",
                            "kms:Encrypt",
                            "kms:GenerateDataKey",
                            "kms:ReEncrypt*",
                        ],
                        resources=[s3_kms_key_arn],
                        conditions={
                            "ForAnyValue:StringEquals": {
                                "kms:ViaService": [
                                    f"s3.{self.region}.amazonaws.com",
                                    f"bedrock.{self.region}.amazonaws.com",
                                ]
                            }
                        },
                    )
                )

            # Provide the full CFN shape and bypass missing generated types via Any cast
            storage_configuration = cast(
                Any,
                {
                    "Type": "S3_VECTORS",
                    "S3VectorsConfiguration": {
                        "VectorBucketArn": vector_bucket_arn,
                        **(
                            {"IndexArn": index_arn_env or index_arn_ssm}
                            if (index_arn_env or index_arn_ssm)
                            else {}
                        ),
                        **(
                            {"IndexName": index_name_env or index_name_ssm}
                            if (index_name_env or index_name_ssm)
                            else {}
                        ),
                    },
                },
            )

            knowledge_base = bedrock.CfnKnowledgeBase(
                self,
                f"{spec.slug.capitalize()}KnowledgeBase",
                name=kb_name,
                description=spec.description,
                role_arn=role.role_arn,
                knowledge_base_configuration=bedrock.CfnKnowledgeBase.KnowledgeBaseConfigurationProperty(
                    type="VECTOR",
                    vector_knowledge_base_configuration=bedrock.CfnKnowledgeBase.VectorKnowledgeBaseConfigurationProperty(
                        embedding_model_arn=spec.embedding_model_arn,
                    ),
                ),
                storage_configuration=storage_configuration,
            )

            data_source = bedrock.CfnDataSource(
                self,
                f"{spec.slug.capitalize()}DataSource",
                knowledge_base_id=knowledge_base.attr_knowledge_base_id,
                name=f"{kb_name}-source",
                description=f"Documents for {kb_name}",
                data_source_configuration=bedrock.CfnDataSource.DataSourceConfigurationProperty(
                    type="S3",
                    s3_configuration=bedrock.CfnDataSource.S3DataSourceConfigurationProperty(
                        bucket_arn=document_bucket.bucket_arn,
                        inclusion_prefixes=[spec.source_prefix],
                    ),
                ),
            )
            data_source.node.add_dependency(knowledge_base)

            param = ssm.StringParameter(
                self,
                f"{spec.slug.capitalize()}KnowledgeBaseArnParam",
                parameter_name=f"/connect/{project}/{environment_name}/bedrock/kb/{spec.slug}/arn",
                string_value=knowledge_base.attr_knowledge_base_arn,
            )
            param.node.add_dependency(knowledge_base)

            self.knowledge_base_arns_by_slug[spec.slug] = knowledge_base.attr_knowledge_base_arn

    @staticmethod
    def _build_kb_role_name(project: str, environment_name: str, slug: str) -> str:
        base = f"AmazonBedrockExecutionRoleForKnowledgeBase_{project}_{environment_name}_{slug}"
        sanitized = "".join(ch if ch.isalnum() or ch in "-_/+=,.@" else "-" for ch in base)
        sanitized = sanitized.strip("-") or "AmazonBedrockExecutionRoleForKnowledgeBase"
        return sanitized[:64]

