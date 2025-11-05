### KMS policies used by the CDK app (Account A keys → used from Account B)

This folder contains the customer-managed KMS key policies used when the CDK app (in Account B) consumes keys that live in Account A. There are two keys/policies with different scopes:

- **s3_resource_key_policy.json**: Grants cross‑account use of the S3 encryption key, but only via the S3 service. Used for S3 buckets and S3‑driven integrations.
- **other_resources_key_policy.json**: Grants cross‑account use of the “default/other services” key via an allow‑list of AWS services (Connect, Wisdom, Lambda, Logs, etc.). Used for non‑S3 encryption and service‑side data keys/grants.

### Where these keys are used in the CDK application

- Import both keys and encrypt the artifacts S3 bucket with the S3 key; also issue a role that can use the S3 key only via S3, and the “other services” key via an allow‑list.

```45:60:infra/stacks/core_stack.py
        # Import cross-account KMS keys
        self.default_kms_key = kms.Key.from_key_arn(self, "DefaultKmsKey", default_kms_key_arn)
        self.s3_kms_key = kms.Key.from_key_arn(self, "S3KmsKey", s3_kms_key_arn)

        # S3 bucket ... encrypted with the S3 key
        self.artifacts_bucket = s3.Bucket(
            self,
            "ArtifactsBucket",
            bucket_name=f"{project}-{environment_name}-artifacts-{self.account}-{self.region}",
            encryption=s3.BucketEncryption.KMS,
            encryption_key=self.s3_kms_key,
            ...
        )
```

```128:146:infra/stacks/core_stack.py
                # KMS permissions to S3 key, but only via S3 service
                iam.PolicyStatement(
                    sid="UseS3KmsKeyViaS3Only",
                    effect=iam.Effect.ALLOW,
                    actions=["kms:Encrypt","kms:Decrypt","kms:ReEncrypt*","kms:GenerateDataKey","kms:DescribeKey","kms:CreateGrant"],
                    resources=[s3_kms_key_arn],
                    conditions={"StringEquals": {"kms:ViaService": f"s3.{self.region}.amazonaws.com"}},
                ),
```

```151:184:infra/stacks/core_stack.py
        # Use other-services key via allowed services list
        other_services_policy = iam.Policy(
            ...
            statements=[
                iam.PolicyStatement(
                    sid="UseOtherServicesKmsKeyViaAllowedServices",
                    actions=["kms:Encrypt","kms:Decrypt","kms:ReEncrypt*","kms:GenerateDataKey","kms:DescribeKey","kms:CreateGrant"],
                    resources=[default_kms_key_arn],
                    conditions={"StringEquals": {"kms:ViaService": via_services_fqdn}},
                )
            ],
        )
```

- Amazon Q in Connect (Wisdom) integration: FAQs S3 bucket encrypted with the S3 key; AppIntegrations DataIntegration uses the same key; Wisdom KnowledgeBase and Assistant (the “domain”) are encrypted with the “other services” key.

```217:224:infra/stacks/external_refs_stack.py
            faqs_bucket = s3.Bucket(
                self,
                "FaqsBucket",
                bucket_name=f"{project}-{environment_name}-faqs",
                block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
                encryption=s3.BucketEncryption.KMS,
                encryption_key=kms.Key.from_key_arn(self, "FaqsBucketKmsKey", s3_kms_key_arn),
            )
```

```247:252:infra/stacks/external_refs_stack.py
            data_integration = appintegrations.CfnDataIntegration(
                ...
                kms_key=s3_kms_key_arn,
                name=f"{project}-{environment_name}-faqs-s3",
                source_uri=f"s3://{faqs_bucket.bucket_name}",
            )
```

```259:273:infra/stacks/external_refs_stack.py
            domain = wisdom.CfnKnowledgeBase(
                ...
                # Encrypt knowledge base metadata using the customer managed key
                server_side_encryption_configuration=wisdom.CfnKnowledgeBase.ServerSideEncryptionConfigurationProperty(
                    kms_key_id=default_kms_key_arn or None
                ),
                source_configuration=wisdom.CfnKnowledgeBase.SourceConfigurationProperty(...),
            )
```

```276:286:infra/stacks/external_refs_stack.py
            assistant = wisdom.CfnAssistant(
                ...
                # Encrypt recommendation excerpts using the Account A KMS key
                server_side_encryption_configuration=wisdom.CfnAssistant.ServerSideEncryptionConfigurationProperty(
                    kms_key_id=default_kms_key_arn or None
                ),
            )
```

---

### s3_resource_key_policy.json — statement guide

- **EnableIAMUserPermissions**: Full admin on the key to the Account A root. Standard bootstrap.
- **AllowCrossAccountS3Only**: Lets Account B use this key, but only when the caller is the S3 service in `us-east-1` (`kms:ViaService = s3.us-east-1.amazonaws.com`).
  - Used by the artifacts bucket and the FAQs bucket. The CDK also enforces S3‑only in the inline policy (`UseS3KmsKeyViaS3Only`).
- **AllowCfnExecRoleCreateGrant**: Allows the CloudFormation execution role (created by CDK in Account B) to create and manage grants while deploying S3 resources that require the key.
  - Actions: `kms:CreateGrant`, `kms:DescribeKey`, `kms:ListGrants`, `kms:RevokeGrant` with a principal ARN pattern `cdk-*-cfn-exec-role-...`.
- **AllowAppIntegrationsToUseKey / AllowAppIntegrationsUseKey**: Lets the AppIntegrations service use the key via its service endpoint for reading S3 content that backs the Wisdom knowledge base ingestion.
  - Condition `kms:ViaService = app-integrations.us-east-1.amazonaws.com` prevents direct use outside the service.

### other_resources_key_policy.json — statement guide

- **EnableIAMUserPermissions**: Full admin on the key to Account A root.
- **AllowCrossAccountAccessForAWSResources**: Lets Account B use this key through a specific set of AWS services via `kms:ViaService` (Connect, Wisdom, Lambda, Step Functions, API Gateway, SQS/SNS, DynamoDB, Logs, etc.).
  - Used by the CDK for encrypting the Wisdom KnowledgeBase and Assistant, and to allow those services to generate data keys and decrypt on your behalf.
- **AllowCloudWatchLogsUseForConnectFlowsFrom704400751539**: Allows CloudWatch Logs to use the key for Amazon Connect flow logging in Account B; scoped by encryption context ARN for `/aws/connect/*`.
- **AllowCloudWatchLogsUseForLambdaLogsFrom704400751539**: Same as above for Lambda log groups (`/aws/lambda/*`).
- **AllowCloudWatchLogsDescribeKey**: Minimal `DescribeKey` access for Logs.
- **AllowCfnExecRoleDescribeKey / AllowCfnExecRoleCreateGrant / AllowCfnExecRoleGrantMaintenance**: Lets the CDK/CloudFormation execution role in Account B create and maintain grants to this key during deployments.

### Why this split?

- S3 access patterns are constrained to S3 only (least privilege, simpler auditing) while other services (Connect, Wisdom/Q, Lambda, Logs, etc.) use a separate key with explicit service allow‑list. This mirrors the inline IAM policies emitted by the CDK and prevents accidental direct KMS use from Account B.

### Region and accounts

- These policies assume region `us-east-1`, Account A is the key owner (`043037169024`), and Account B is the deploying/Connect account (`704400751539`). Adjust if your environment differs.


