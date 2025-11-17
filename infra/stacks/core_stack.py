from typing import Optional

import aws_cdk as cdk
from aws_cdk import (
    RemovalPolicy,
    Stack,
    aws_connect as connect,
    aws_iam as iam,
    aws_kms as kms,
    aws_logs as logs,
    aws_s3 as s3,
    aws_ssm as ssm,
)


class CoreStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        use_kms: bool = True,
        retain_connect_instance: bool = False,
        s3_kms_key_arn: str,
        default_kms_key_arn: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Import cross-account KMS keys only when enabled
        self.default_kms_key = None
        self.s3_kms_key = None
        if use_kms:
            # Validate KMS key ARNs
            if not default_kms_key_arn or not default_kms_key_arn.startswith("arn:"):
                raise ValueError(
                    f"default_kms_key_arn must be a valid ARN starting with 'arn:' . "
                    f"Received: '{default_kms_key_arn}'. "
                    f"Please set the DEFAULT_KMS_KEY_ARN environment variable or pass it via the deploy script."
                )
            if not s3_kms_key_arn or not s3_kms_key_arn.startswith("arn:"):
                raise ValueError(
                    f"s3_kms_key_arn must be a valid ARN starting with 'arn:' . "
                    f"Received: '{s3_kms_key_arn}'. "
                    f"Please set the S3_KMS_KEY_ARN environment variable or pass it via the deploy script."
                )
            self.default_kms_key = kms.Key.from_key_arn(self, "DefaultKmsKey", default_kms_key_arn)
            self.s3_kms_key = kms.Key.from_key_arn(self, "S3KmsKey", s3_kms_key_arn)

        # S3 bucket for Call recordings / exports (not required to exist, but common best practice)
        if use_kms:
            self.artifacts_bucket = s3.Bucket(
                self,
                "ArtifactsBucket",
                bucket_name=f"{project}-{environment_name}-artifacts-{self.account}-{self.region}",
                encryption=s3.BucketEncryption.KMS,
                encryption_key=self.s3_kms_key,
                block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
                enforce_ssl=True,
                versioned=True,
                removal_policy=RemovalPolicy.RETAIN,
            )
        else:
            self.artifacts_bucket = s3.Bucket(
                self,
                "ArtifactsBucket",
                bucket_name=f"{project}-{environment_name}-artifacts-{self.account}-{self.region}",
                encryption=s3.BucketEncryption.S3_MANAGED,
                block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
                enforce_ssl=True,
                versioned=True,
                removal_policy=RemovalPolicy.RETAIN,
            )

        def build_connect_slr_suffix(project_name: str, env_name: str) -> str:
            """
            Amazon Connect allows only one default service-linked role name per account.
            When another stack attempts to create the same role, it must provide a suffix.
            IAM role names are limited to 64 characters and the final role name is
            AWSServiceRoleForAmazonConnect_<suffix>.
            """

            base_role_name = "AWSServiceRoleForAmazonConnect"
            max_role_length = 64
            delimiter = "_"
            max_suffix_length = max_role_length - len(base_role_name) - len(delimiter)

            candidate = f"{project_name}-{env_name}".strip("-_")
            sanitized = "".join(ch for ch in candidate if ch.isalnum() or ch in "-_")
            if not sanitized:
                sanitized = self.account
            trimmed = sanitized[:max_suffix_length] if max_suffix_length > 0 else sanitized
            return trimmed or self.account

        retention_policy = cdk.CfnDeletionPolicy.RETAIN if retain_connect_instance else cdk.CfnDeletionPolicy.DELETE

        connect_service_linked_role = iam.CfnServiceLinkedRole(
            self,
            "AmazonConnectServiceLinkedRole",
            aws_service_name="connect.amazonaws.com",
            description="Service-linked role required for Amazon Connect to access AWS resources",
            custom_suffix=build_connect_slr_suffix(project, environment_name),
        )
        connect_service_linked_role.cfn_options.deletion_policy = retention_policy
        connect_service_linked_role.cfn_options.update_replace_policy = retention_policy

        # Amazon Connect instance
        # Note: If an instance already exists, import via SSM/Context instead. Here we create a new one.
        # Set deletion policy to RETAIN to prevent deletion hangs when resources are still attached.
        # Connect instances cannot be deleted if they have active flows, queues, or other resources.
        self.connect_instance = connect.CfnInstance(
            self,
            "ConnectInstance",
            attributes=connect.CfnInstance.AttributesProperty(
                inbound_calls=True,
                outbound_calls=True,
                contactflow_logs=True,
                contact_lens=True,
                early_media=True,
            ),
            identity_management_type="CONNECT_MANAGED",
            instance_alias=f"{project}-{environment_name}",
        )
        # Prevent accidental deletion - Connect instances must be manually cleaned up
        self.connect_instance.cfn_options.deletion_policy = retention_policy
        self.connect_instance.cfn_options.update_replace_policy = retention_policy
        self.connect_instance.node.add_dependency(connect_service_linked_role)

        # Log group for flows
        logs.LogGroup(
            self,
            "ConnectFlowLogs",
            log_group_name=f"/aws/connect/{project}/{environment_name}/flows",
            retention=logs.RetentionDays.ONE_YEAR,
            removal_policy=RemovalPolicy.RETAIN,
        )

        connect_service_principal = iam.ServicePrincipal("connect.amazonaws.com")
        self.artifacts_bucket.add_to_resource_policy(
            iam.PolicyStatement(
                sid="AllowConnectServiceWrite",
                effect=iam.Effect.ALLOW,
                principals=[connect_service_principal],
                actions=["s3:PutObject", "s3:PutObjectAcl", "s3:AbortMultipartUpload"],
                resources=[self.artifacts_bucket.arn_for_objects("*")],
                conditions={
                    "StringEquals": {
                        "aws:SourceAccount": self.account,
                        "aws:SourceArn": self.connect_instance.attr_arn,
                    }
                },
            )
        )
        self.artifacts_bucket.add_to_resource_policy(
            iam.PolicyStatement(
                sid="AllowConnectServiceList",
                effect=iam.Effect.ALLOW,
                principals=[connect_service_principal],
                actions=["s3:GetBucketLocation", "s3:ListBucket"],
                resources=[self.artifacts_bucket.bucket_arn],
                conditions={"StringEquals": {"aws:SourceAccount": self.account}},
            )
        )

        # Use the "other services" KMS key (default_kms_key) for Amazon Connect
        # storage configs, while keeping the S3 bucket itself encrypted with
        # the dedicated S3 KMS key (s3_kms_key). This aligns with the key
        # policies in Account A, where Connect is allowed to use the
        # OtherServicesKMSKey but not the S3KMSKey directly.
        s3_encryption_config = None
        if self.default_kms_key:
            s3_encryption_config = connect.CfnInstanceStorageConfig.EncryptionConfigProperty(
                encryption_type="KMS",
                key_id=self.default_kms_key.key_arn,
            )

        def build_prefix(suffix: str) -> str:
            normalized_suffix = suffix.strip("/")
            env_prefix = environment_name.strip("/")
            if env_prefix:
                return f"{env_prefix}/{normalized_suffix}"
            return normalized_suffix

        storage_targets = [
            ("CallRecordingStorage", "CALL_RECORDINGS", "call-recordings"),
            ("ChatTranscriptStorage", "CHAT_TRANSCRIPTS", "chat-transcripts"),
            ("ScheduledReportsStorage", "SCHEDULED_REPORTS", "reports"),
        ]

        for logical_id, resource_type, folder in storage_targets:
            connect.CfnInstanceStorageConfig(
                self,
                logical_id,
                instance_arn=self.connect_instance.attr_arn,
                resource_type=resource_type,
                storage_type="S3",
                s3_config=connect.CfnInstanceStorageConfig.S3ConfigProperty(
                    bucket_name=self.artifacts_bucket.bucket_name,
                    bucket_prefix=build_prefix(folder),
                    encryption_config=s3_encryption_config,
                ),
            )

        # ---------------------------------------------------------------------
        # Cross-account KMS access role in Account B (this account)
        #   - Matches policy JSONs provided by user but parameterized with env ARNs
        #   - Grants:
        #       * S3 Put/Get to artifacts bucket when using SSE-KMS with S3 key
        #       * KMS use of S3 key via S3 only
        #       * KMS use of Default key via an allow-list of services
        # ---------------------------------------------------------------------
        if use_kms:
            role_name = f"AccountB-With-AccountA-KMSKey-Role-{environment_name}"
            kms_access_role = iam.Role(
                self,
                "AccountBKmsAccessRole",
                role_name=role_name,
                assumed_by=iam.AccountPrincipal(self.account),
                description="Role permitting use of Account A KMS keys for S3 and other services",
            )

        # Inline policy: S3 Put/Get with SSE-KMS and ListBucket
            s3_policy = iam.Policy(
                self,
                "S3KmsEnforcedAccessPolicy",
                policy_name=f"{project}-{environment_name}-s3-kms-access",
                statements=[
                    iam.PolicyStatement(
                        sid="S3PutGetWithKms",
                        effect=iam.Effect.ALLOW,
                        actions=["s3:PutObject", "s3:GetObject"],
                        resources=[self.artifacts_bucket.arn_for_objects("*")],
                        conditions={
                            "StringEqualsIfExists": {
                                "s3:x-amz-server-side-encryption": "aws:kms",
                                "s3:x-amz-server-side-encryption-aws-kms-key-id": s3_kms_key_arn,
                            }
                        },
                    ),
                    iam.PolicyStatement(
                        sid="S3ListBucket",
                        effect=iam.Effect.ALLOW,
                        actions=["s3:ListBucket"],
                        resources=[self.artifacts_bucket.bucket_arn],
                    ),
                    # KMS permissions to S3 key, but only via S3 service
                    iam.PolicyStatement(
                        sid="UseS3KmsKeyViaS3Only",
                        effect=iam.Effect.ALLOW,
                        actions=[
                            "kms:Encrypt",
                            "kms:Decrypt",
                            "kms:ReEncrypt*",
                            "kms:GenerateDataKey",
                            "kms:DescribeKey",
                            "kms:CreateGrant",
                        ],
                        resources=[s3_kms_key_arn],
                        conditions={
                            "StringEquals": {
                                "kms:ViaService": f"s3.{self.region}.amazonaws.com",
                            }
                        },
                    ),
                ],
            )
            kms_access_role.attach_inline_policy(s3_policy)

            # Inline policy: Use other-services key via allowed services list
            via_services = [
                "connect", "lex", "lambda", "states", "events", "apigateway", "sqs", "sns",
                "dynamodb", "quicksight", "iam", "kms", "cognito-idp", "cognito-identity",
                "secretsmanager", "cloudtrail", "polly", "kinesis", "kinesisanalytics",
                "firehose", "ses", "logs", "app-integrations",
            ]
            via_services_fqdn = [f"{svc}.{self.region}.amazonaws.com" for svc in via_services]

            other_services_policy = iam.Policy(
                self,
                "OtherServicesKmsAccessPolicy",
                policy_name=f"{project}-{environment_name}-other-services-kms-access",
                statements=[
                    iam.PolicyStatement(
                        sid="UseOtherServicesKmsKeyViaAllowedServices",
                        effect=iam.Effect.ALLOW,
                        actions=[
                            "kms:Encrypt",
                            "kms:Decrypt",
                            "kms:ReEncrypt*",
                            "kms:GenerateDataKey",
                            "kms:DescribeKey",
                            "kms:CreateGrant",
                        ],
                        resources=[default_kms_key_arn],
                        conditions={
                            # Use multi-value condition operator so that IAM treats
                            # the list of services as "any of these" instead of
                            # requiring legacy single-string parsing.
                            "ForAnyValue:StringEquals": {
                                "kms:ViaService": via_services_fqdn,
                            },
                        },
                    )
                ],
            )
            kms_access_role.attach_inline_policy(other_services_policy)

        # Publish the role ARN to SSM for discovery
        if use_kms:
            ssm.StringParameter(
                self,
                "AccountBKmsAccessRoleArnParam",
                parameter_name=f"/connect/{project}/{environment_name}/iam/kms-cross-account/role-arn",
                string_value=kms_access_role.role_arn,
            )

        # Publish essential parameters
        self.connect_instance_id_param = ssm.StringParameter(
            self,
            "ConnectInstanceIdParam",
            parameter_name=f"/connect/{project}/{environment_name}/instance/id",
            string_value=self.connect_instance.ref,
        )
        self.connect_instance_arn_param = ssm.StringParameter(
            self,
            "ConnectInstanceArnParam",
            parameter_name=f"/connect/{project}/{environment_name}/instance/arn",
            string_value=self.connect_instance.attr_arn,
        )

        # Artifacts bucket name in SSM for cross-stack lookups (prompt upload)
        self.artifacts_bucket_name_param = ssm.StringParameter(
            self,
            "ArtifactsBucketNameParam",
            parameter_name=f"/connect/{project}/{environment_name}/artifacts/bucket",
            string_value=self.artifacts_bucket.bucket_name,
        )


