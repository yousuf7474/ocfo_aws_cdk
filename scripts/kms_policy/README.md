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
  - Includes `"kms:GrantIsForAWSResource": "true"` to ensure grants are only created for AWS resources (least privilege, mitigates accidental user-directed grants).
- **AppIntegrations use (single statement)**: Lets the AppIntegrations service use the key via its service endpoint for reading S3 content that backs the Wisdom knowledge base ingestion.
  - Condition `kms:ViaService = app-integrations.us-east-1.amazonaws.com` prevents direct use outside the service. Duplicate statement removed.

### other_resources_key_policy.json — statement guide

- **EnableIAMUserPermissions**: Full admin on the key to Account A root.
- **AllowAmazonConnectServiceUseForQDomain**: Allows the Connect service to use the key with minimal permissions required by Q-in-Connect/Wisdom, constrained by `kms:ViaService = connect.us-east-1.amazonaws.com`.
- **AllowCrossAccountAccessForAWSResources**: Lets Account B use this key through an allow‑list of AWS services via `kms:ViaService`.
  - The list is limited to services used by the stacks, e.g. `connect`, `lex`, `lambda`, `states`, `events`, `apigateway`, `sqs`, `sns`, `dynamodb`, `quicksight`, `iam`, `kms`, `cognito-idp`, `cognito-identity`, `secretsmanager`, `cloudtrail`, `polly`, `kinesis`, `kinesisanalytics`, `firehose`, `ses`, `logs`, `app-integrations` (all `us-east-1`).
  - Includes `"kms:GrantIsForAWSResource": "true"` on grant-related paths to ensure grants are only for AWS resources.
- **CloudWatch Logs statements removed**: Explicit service‑principal statements for Logs (flows, Lambda, DescribeKey) were removed because no log groups are CMK‑encrypted by these keys. If you later encrypt log groups with these keys, reintroduce narrowly scoped Logs statements.
- **AllowCfnExecRoleDescribeKey / AllowCfnExecRoleCreateGrant / AllowCfnExecRoleGrantMaintenance**: Lets the CDK/CloudFormation execution role in Account B describe the key and create/maintain grants during deployments, scoped to the `cdk-*-cfn-exec-role-...` ARN pattern and using `kms:GrantIsForAWSResource` where applicable.

### Why `AllowCfnExecRoleDescribeKey` (lines 80–93) is necessary and a best practice

The CDK/CloudFormation execution role must call `kms:DescribeKey` during deployments to validate key state and permissions and to attach encryption to resources that depend on this key. Granting this read‑only permission is an AWS‑recommended pattern for cross‑account KMS usage because:

- It is strictly read‑only: no key material access or grant creation capability is provided by `DescribeKey`.
- It is tightly scoped: the principal is constrained to the Account B CloudFormation execution role using an ARN pattern (`cdk-*-cfn-exec-role-...`).
- It prevents deployment failures: without `DescribeKey`, CloudFormation frequently fails with `AccessDeniedException` when evaluating dependencies or when creating service‑side grants.
- It pairs with least‑privilege grants: `CreateGrant` is handled in a separate statement with `"kms:GrantIsForAWSResource": "true"` to ensure grants are only created for AWS resources, not end users.

This balance of minimal read access plus tightly controlled grant permissions is the canonical, least‑privilege setup for cross‑account KMS integration used by CDK and AWS services.

### Why this split?

- S3 access patterns are constrained to S3 only (least privilege, simpler auditing) while other services (Connect, Wisdom/Q, Lambda, Logs, etc.) use a separate key with explicit service allow‑list. This mirrors the inline IAM policies emitted by the CDK and prevents accidental direct KMS use from Account B.

### Region and accounts

- These policies assume region `us-east-1`, Account A is the key owner (`043037169024`), and Account B is the deploying/Connect account (`704400751539`). Adjust if your environment differs.


