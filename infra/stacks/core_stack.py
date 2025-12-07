import os
import re

import aws_cdk as cdk
from aws_cdk import (
    Duration,
    RemovalPolicy,
    Stack,
    aws_connect as connect,
    aws_iam as iam,
    aws_kinesis as kinesis,
    aws_kms as kms,
    aws_lambda as _lambda,
    aws_kinesisfirehose as firehose,
    aws_logs as logs,
    aws_s3 as s3,
    aws_ssm as ssm,
    custom_resources as cr,
)
try:
    from ..utils.naming import dns_compliant_name
except ImportError:  # pragma: no cover - fallback when running as script
    from utils.naming import dns_compliant_name  # type: ignore


def _sanitize_instance_alias(value: str) -> str:
    """Amazon Connect aliases support letters, numbers, and hyphens only."""
    sanitized = re.sub(r"[^A-Za-z0-9-]", "-", value or "")
    sanitized = re.sub(r"-{2,}", "-", sanitized).strip("-").lower()
    if not sanitized:
        sanitized = "connect-instance"
    # Alias must be <= 63 characters (per service doc); keep last 63 to preserve env suffix.
    if len(sanitized) > 63:
        sanitized = sanitized[-63:]
    if not sanitized[0].isalpha():
        sanitized = f"c{sanitized}"
        if len(sanitized) > 63:
            sanitized = sanitized[:63]
    return sanitized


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
                    f"Please set the instance-specific DEFAULT_KMS_KEY_ARN environment variable or pass it via the deploy script."
                )
            if not s3_kms_key_arn or not s3_kms_key_arn.startswith("arn:"):
                raise ValueError(
                    f"s3_kms_key_arn must be a valid ARN starting with 'arn:' . "
                    f"Received: '{s3_kms_key_arn}'. "
                    f"Please set the instance-specific S3_KMS_KEY_ARN environment variable or pass it via the deploy script."
                )
            self.default_kms_key = kms.Key.from_key_arn(self, "DefaultKmsKey", default_kms_key_arn)
            self.s3_kms_key = kms.Key.from_key_arn(self, "S3KmsKey", s3_kms_key_arn)

        bucket_name = dns_compliant_name(project, environment_name, "artifacts", self.account, self.region)
        # S3 bucket for Call recordings / exports
        if use_kms:
            self.artifacts_bucket = s3.Bucket(
                self,
                "ArtifactsBucket",
                bucket_name=bucket_name,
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
                bucket_name=bucket_name,
                encryption=s3.BucketEncryption.S3_MANAGED,
                block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
                enforce_ssl=True,
                versioned=True,
                removal_policy=RemovalPolicy.RETAIN,
            )

        connect_slr_name = "AWSServiceRoleForAmazonConnect"

        slr_lambda = _lambda.Function(
            self,
            "ConnectSlrManagerFunction",
            runtime=_lambda.Runtime.PYTHON_3_11,
            handler="app.handler",
            code=_lambda.Code.from_asset(
                os.path.join(
                    os.path.dirname(__file__),
                    "..",
                    "..",
                    "lambda",
                    "service_linked_role_manager",
                )
            ),
            timeout=Duration.seconds(60),
        )
        slr_lambda.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "iam:CreateServiceLinkedRole",
                    "iam:GetRole",
                    "iam:UpdateRoleDescription",
                ],
                resources=["*"],
            )
        )

        slr_provider = cr.Provider(
            self,
            "ConnectSlrProvider",
            on_event_handler=slr_lambda,
            log_retention=logs.RetentionDays.ONE_WEEK,
        )

        connect_service_linked_role = cdk.CustomResource(
            self,
            "AmazonConnectServiceLinkedRole",
            service_token=slr_provider.service_token,
            properties={
                "RoleName": connect_slr_name,
                "ServiceName": "connect.amazonaws.com",
                "Description": "Service-linked role required for Amazon Connect to access AWS resources",
            },
        )
        connect_service_linked_role.apply_removal_policy(cdk.RemovalPolicy.RETAIN)

        instance_alias = _sanitize_instance_alias(f"{project}-{environment_name}")
        connect_instance_resource = connect.CfnInstance(
            self,
            "ConnectInstance",
            instance_alias=instance_alias,
            identity_management_type="SAML",
            attributes=connect.CfnInstance.AttributesProperty(
                inbound_calls=True,
                outbound_calls=True,
                contactflow_logs=True,  # Flow logs
                contact_lens=True,  # Contact Lens analytics
                auto_resolve_best_voices=True,
                early_media=True,
                use_custom_tts_voices=True,
            ),
        )
        self.connect_instance_id = connect_instance_resource.attr_id
        self.connect_instance_arn = connect_instance_resource.attr_arn
        # Always retain the Connect instance to prevent accidental deletion during stack destroy.
        connect_instance_resource.apply_removal_policy(RemovalPolicy.RETAIN)
        connect_instance_resource.cfn_options.deletion_policy = cdk.CfnDeletionPolicy.RETAIN
        cdk.Annotations.of(self).add_info(
            "Created Amazon Connect instance with inbound/outbound calling, flow logs, Contact Lens, "
            "and enhanced media features enabled."
        )

        # Log group for flows
        flow_logs = logs.LogGroup(
            self,
            "ConnectFlowLogs",
            log_group_name=f"/aws/connect/{project}/{environment_name}/flows",
            retention=logs.RetentionDays.ONE_YEAR,
            removal_policy=RemovalPolicy.RETAIN,
        )
        flow_logs.node.add_dependency(connect_service_linked_role)
        flow_logs.node.add_dependency(connect_instance_resource)

        # S3 bucket policies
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
                        "aws:SourceArn": self.connect_instance_arn,
                    }
                },
            )
        )
        # Allow Firehose delivery to write streaming data (CTR/agent events) into the bucket
        firehose_principal = iam.ServicePrincipal("firehose.amazonaws.com")
        firehose_write_statement = iam.PolicyStatement(
            sid="AllowFirehoseWrite",
            effect=iam.Effect.ALLOW,
            principals=[firehose_principal],
            actions=[
                "s3:PutObject",
                "s3:AbortMultipartUpload",
                "s3:PutObjectAcl",
            ],
            resources=[self.artifacts_bucket.arn_for_objects("data-streaming/*")],
            conditions={"StringEquals": {"aws:SourceAccount": self.account}},
        )
        self.artifacts_bucket.add_to_resource_policy(firehose_write_statement)
        self.artifacts_bucket.add_to_resource_policy(
            iam.PolicyStatement(
                sid="AllowFirehoseList",
                effect=iam.Effect.ALLOW,
                principals=[firehose_principal],
                actions=["s3:GetBucketLocation", "s3:ListBucket"],
                resources=[self.artifacts_bucket.bucket_arn],
                conditions={"StringEquals": {"aws:SourceAccount": self.account}},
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

        # Storage configs
        # Use the S3 KMS key for Amazon Connect S3 storage configs to avoid
        # cross-account KMS policy gaps on the "other-services" key.
        s3_encryption_config = None
        if self.s3_kms_key:
            s3_encryption_config = connect.CfnInstanceStorageConfig.EncryptionConfigProperty(
                encryption_type="KMS",
                key_id=self.s3_kms_key.key_arn,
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
            storage_cfg = connect.CfnInstanceStorageConfig(
                self,
                logical_id,
                instance_arn=self.connect_instance_arn,
                resource_type=resource_type,
                storage_type="S3",
                s3_config=connect.CfnInstanceStorageConfig.S3ConfigProperty(
                    bucket_name=self.artifacts_bucket.bucket_name,
                    bucket_prefix=build_prefix(folder),
                    encryption_config=s3_encryption_config,
                ),
            )
            storage_cfg.node.add_dependency(connect_instance_resource)

        # ---------------------------------------------------------------------
        # Data streaming (CTR + Agent events) to Kinesis Firehose
        # ---------------------------------------------------------------------
        streaming_prefix = build_prefix("data-streaming")
        firehose_role = iam.Role(
            self,
            "ConnectFirehoseRole",
            assumed_by=firehose_principal,
            description="Allows Firehose to deliver Connect streaming data",
        )
        self.artifacts_bucket.grant_write(firehose_role, objects_key_pattern=f"{streaming_prefix}/*")
        if use_kms and self.s3_kms_key:
            self.s3_kms_key.grant_encrypt_decrypt(firehose_role)
        firehose_stream = firehose.CfnDeliveryStream(
            self,
            "ConnectCtrFirehose",
            delivery_stream_name=f"{project}-{environment_name}-ctr-stream",
            delivery_stream_type="DirectPut",
            extended_s3_destination_configuration=firehose.CfnDeliveryStream.ExtendedS3DestinationConfigurationProperty(
                bucket_arn=self.artifacts_bucket.bucket_arn,
                role_arn=firehose_role.role_arn,
                prefix=f"{streaming_prefix}/ctr/",
                compression_format="GZIP",
                buffering_hints=firehose.CfnDeliveryStream.BufferingHintsProperty(
                    interval_in_seconds=60,
                    size_in_m_bs=5,
                ),
                encryption_configuration=(
                    firehose.CfnDeliveryStream.EncryptionConfigurationProperty(
                        kms_encryption_config=firehose.CfnDeliveryStream.KMSEncryptionConfigProperty(
                            awskms_key_arn=self.s3_kms_key.key_arn
                        )
                    )
                    if use_kms and self.s3_kms_key
                    else None
                ),
            ),
        )

        # Data stream for Agent Events (requires Kinesis Data Streams, Firehose is unsupported)
        agent_events_stream = kinesis.Stream(
            self,
            "AgentEventsStream",
            stream_name=f"{project}-{environment_name}-agent-events",
            stream_mode=kinesis.StreamMode.PROVISIONED,
            shard_count=1,
            encryption=kinesis.StreamEncryption.MANAGED,
        )

        # Storage config for Contact Trace Records
        ctr_streaming = connect.CfnInstanceStorageConfig(
            self,
            "ContactTraceRecordsStreaming",
            instance_arn=self.connect_instance_arn,
            resource_type="CONTACT_TRACE_RECORDS",
            storage_type="KINESIS_FIREHOSE",
            kinesis_firehose_config=connect.CfnInstanceStorageConfig.KinesisFirehoseConfigProperty(
                firehose_arn=firehose_stream.attr_arn,
            ),
        )
        # Storage config for Agent Events (must target Kinesis Data Streams)
        agent_events_streaming = connect.CfnInstanceStorageConfig(
            self,
            "AgentEventsStreaming",
            instance_arn=self.connect_instance_arn,
            resource_type="AGENT_EVENTS",
            storage_type="KINESIS_STREAM",
            kinesis_stream_config=connect.CfnInstanceStorageConfig.KinesisStreamConfigProperty(
                stream_arn=agent_events_stream.stream_arn,
            ),
        )
        if connect_instance_resource:
            firehose_stream.node.add_dependency(connect_instance_resource)
            ctr_streaming.node.add_dependency(connect_instance_resource)
            agent_events_stream.node.add_dependency(connect_instance_resource)
            agent_events_streaming.node.add_dependency(connect_instance_resource)

        # ---------------------------------------------------------------------
        # Cross-account KMS access role
        #   - Matches policy JSONs provided by user but parameterized with env ARNs
        #   - Grants:
        #       * S3 Put/Get to artifacts bucket when using SSE-KMS with S3 key
        #       * KMS use of S3 key via S3 only
        #       * KMS use of Default key via an allow-list of services
        # ---------------------------------------------------------------------
        if use_kms:
            raw_role_name = f"{project}-{environment_name}-kms-access-role"
            role_name = re.sub(r"[^A-Za-z0-9+=,.@_-]", "-", raw_role_name).strip("-") or "kms-access-role"
            if len(role_name) > 64:
                role_name = role_name[:64]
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
            ssm.StringParameter(
                self,
                "AccountBKmsAccessRoleArnParam",
                parameter_name=f"/connect/{project}/{environment_name}/iam/kms-cross-account/role-arn",
                string_value=kms_access_role.role_arn,
            )

        # ---------------------------------------------------------------------
        # SAML SSO Configuration for Azure AD
        # Based on AWS Workshop: https://catalog.workshops.aws/workshops/33e6d0e7-f927-4531-abb1-f28a86ba0872/en-US/3-sso-amazonconnect-azuread/2-create-the-iam-policies
        # ---------------------------------------------------------------------
        
        # Construct instance identifier for environment variable lookup
        instance_identifier = f"{project}-{environment_name}".replace("-", "_").upper()
        
        # Get SAML metadata from environment variable only (optional - can be added later)
        # Note: SSM parameter lookup removed to avoid deployment failures when parameter doesn't exist
        # To provide SAML metadata, set environment variable: SAML_METADATA_DOCUMENT_{INSTANCE_IDENTIFIER}
        # Example: SAML_METADATA_DOCUMENT_OTR_AWS_DEV="<XML content>"
        saml_metadata_document = os.getenv(f"SAML_METADATA_DOCUMENT_{instance_identifier}", "")
        if not saml_metadata_document:
            # SAML metadata not provided - SAML provider will not be created
            # Role will be created with placeholder trust policy that can be updated later
            saml_metadata_document = None
        
        # Create IAM SAML Provider (only if metadata is provided)
        saml_provider = None
        if saml_metadata_document:
            saml_provider = iam.SamlProvider(
                self,
                "ConnectSamlProvider",
                metadata_document=iam.SamlMetadataDocument.from_xml(saml_metadata_document),
                name=f"{project}-{environment_name}-connect-saml-provider",
            )
        
        # Create IAM Role for SAML federation
        # This role will be assumed by users authenticated via Azure AD SAML
        saml_role_name = f"{project}-{environment_name}-connect-saml-role"
        # Sanitize role name (IAM role names have specific requirements)
        saml_role_name = re.sub(r"[^A-Za-z0-9+=,.@_-]", "-", saml_role_name).strip("-")
        if len(saml_role_name) > 64:
            saml_role_name = saml_role_name[:64]
        
        # Trust policy for SAML provider
        # If SAML provider exists, use it; otherwise create role with placeholder trust
        # NOTE: When you get the Azure AD SAML metadata XML, you can either:
        #   1. Redeploy with SAML_METADATA_DOCUMENT env var set, OR
        #   2. Manually update the role's trust policy in AWS Console to trust the SAML provider
        if saml_provider:
            saml_role_principal = iam.SamlPrincipal(
                saml_provider,
                {
                    "StringEquals": {
                        "SAML:aud": f"https://signin.aws.amazon.com/saml",
                    }
                },
            )
        else:
            # Placeholder principal - role will be created but trust policy needs to be updated
            # when SAML provider is available. This allows the stack to deploy successfully
            # without SAML metadata, and you can update it later.
            # The role trust policy will need to be manually updated to trust the SAML provider
            # once you have the Azure AD metadata XML.
            saml_role_principal = iam.AccountPrincipal(self.account)
        
        saml_federation_role = iam.Role(
            self,
            "ConnectSamlFederationRole",
            role_name=saml_role_name,
            assumed_by=saml_role_principal,
            description=f"SAML federation role for Amazon Connect instance {instance_alias}",
            max_session_duration=Duration.hours(12),
        )
        
        # Create IAM Managed Policy for Connect access (azure_federation_policy)
        # This policy allows the role to get federation tokens for the Connect instance
        # Matches the workshop policy format exactly - creates a standalone managed policy
        # Note: Using new logical ID to avoid CloudFormation resource type change error
        azure_federation_policy = iam.ManagedPolicy(
            self,
            "AzureFederationManagedPolicy",
            managed_policy_name=f"{project}-{environment_name}-azure-federation-policy",
            description="Allows federation token access for Amazon Connect instance",
            statements=[
                iam.PolicyStatement(
                    sid="Statement1",
                    effect=iam.Effect.ALLOW,
                    actions=["connect:GetFederationToken"],
                    resources=[f"{self.connect_instance_arn}/user/${{aws:userid}}"],
                ),
            ],
        )
        saml_federation_role.add_managed_policy(azure_federation_policy)
        
        # Create Azure CLI Managed Policy (azure_cli_policy)
        # This policy allows Azure AD to list IAM roles and account aliases during SAML configuration
        # Required for Azure AD to discover IAM roles when configuring SAML
        # Creates a standalone managed policy as shown in the workshop
        # Note: Using new logical ID to avoid CloudFormation resource type change error
        azure_cli_policy = iam.ManagedPolicy(
            self,
            "AzureCliManagedPolicy",
            managed_policy_name=f"{project}-{environment_name}-azure-cli-policy",
            description="Allows Azure AD to list IAM roles and account aliases",
            statements=[
                iam.PolicyStatement(
                    effect=iam.Effect.ALLOW,
                    actions=[
                        "iam:ListRoles",
                        "iam:ListAccountAliases",
                    ],
                    resources=["*"],
                ),
            ],
        )
        saml_federation_role.add_managed_policy(azure_cli_policy)
        
        # Publish SAML role ARN to SSM for reference
        ssm.StringParameter(
            self,
            "ConnectSamlRoleArnParam",
            parameter_name=f"/connect/{project}/{environment_name}/saml/role-arn",
            string_value=saml_federation_role.role_arn,
        )
        
        if saml_provider:
            ssm.StringParameter(
                self,
                "ConnectSamlProviderArnParam",
                parameter_name=f"/connect/{project}/{environment_name}/saml/provider-arn",
                string_value=saml_provider.saml_provider_arn,
            )
        
        # Optional: Create a test IAM user for Connect (can be used for testing before SAML is fully configured)
        # Set environment variable CREATE_TEST_USER_{INSTANCE_IDENTIFIER}=true to enable
        create_test_user = os.getenv(f"CREATE_TEST_USER_{instance_identifier}", "false").lower() == "true"
        if create_test_user:
            test_user = iam.User(
                self,
                "ConnectTestUser",
                user_name=f"{project}-{environment_name}-connect-test-user",
            )
            # Attach the same federation managed policy to the test user
            test_user.add_managed_policy(azure_federation_policy)
            
            ssm.StringParameter(
                self,
                "ConnectTestUserNameParam",
                parameter_name=f"/connect/{project}/{environment_name}/test-user/name",
                string_value=test_user.user_name,
            )

        # Publish essential parameters with overwrite-friendly custom resources
        def put_ssm_parameter(logical_id: str, name: str, value: str) -> cr.AwsCustomResource:
            return cr.AwsCustomResource(
                self,
                logical_id,
                on_create=cr.AwsSdkCall(
                    service="SSM",
                    action="putParameter",
                    parameters={
                        "Name": name,
                        "Value": value,
                        "Type": "String",
                        "Overwrite": True,
                        "Tier": "Standard",
                    },
                    physical_resource_id=cr.PhysicalResourceId.of(f"{logical_id}-{name}"),
                ),
                on_update=cr.AwsSdkCall(
                    service="SSM",
                    action="putParameter",
                    parameters={
                        "Name": name,
                        "Value": value,
                        "Type": "String",
                        "Overwrite": True,
                        "Tier": "Standard",
                    },
                    physical_resource_id=cr.PhysicalResourceId.of(f"{logical_id}-{name}"),
                ),
                policy=cr.AwsCustomResourcePolicy.from_statements(
                    [
                        iam.PolicyStatement(
                            actions=["ssm:PutParameter", "ssm:DeleteParameter"],
                            resources=[
                                (
                                    f"arn:aws:ssm:{self.region}:{self.account}:parameter{name}"
                                    if name.startswith("/")
                                    else f"arn:aws:ssm:{self.region}:{self.account}:parameter/{name}"
                                )
                            ],
                        )
                    ]
                ),
            )

        # Use new logical IDs to avoid resource-type change errors for existing stacks.
        self.connect_instance_id_param = put_ssm_parameter(
            "ConnectInstanceIdParamWriter",
            f"/connect/{project}/{environment_name}/instance/id",
            self.connect_instance_id,
        )
        self.connect_instance_arn_param = put_ssm_parameter(
            "ConnectInstanceArnParamWriter",
            f"/connect/{project}/{environment_name}/instance/arn",
            self.connect_instance_arn,
        )

        # Artifacts bucket name in SSM
        self.artifacts_bucket_name_param = put_ssm_parameter(
            "ArtifactsBucketNameParamWriter",
            f"/connect/{project}/{environment_name}/artifacts/bucket",
            self.artifacts_bucket.bucket_name,
        )


