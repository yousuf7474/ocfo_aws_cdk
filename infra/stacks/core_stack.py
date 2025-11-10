from typing import Optional

import aws_cdk as cdk
from aws_cdk import (
    Duration,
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

        # Amazon Connect instance
        # Note: If an instance already exists, import via SSM/Context instead. Here we create a new one.
        self.connect_instance = connect.CfnInstance(
            self,
            "ConnectInstance",
            attributes=connect.CfnInstance.AttributesProperty(
                inbound_calls=True,
                outbound_calls=False,
                contactflow_logs=True,
                contact_lens=True,
                early_media=True,
            ),
            identity_management_type="CONNECT_MANAGED",
            instance_alias=f"{project}-{environment_name}",
        )

        # Log group for flows
        logs.LogGroup(
            self,
            "ConnectFlowLogs",
            log_group_name=f"/aws/connect/{project}/{environment_name}/flows",
            retention=logs.RetentionDays.ONE_YEAR,
            removal_policy=RemovalPolicy.RETAIN,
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
                            "StringEquals": {
                                "kms:ViaService": via_services_fqdn,
                            }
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


