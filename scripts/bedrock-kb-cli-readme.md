# Bedrock Knowledge Base CLI Deployment Script

## Overview

The `deploy-bedrock-kb.ps1` script automates the deployment and destruction of AWS Bedrock Knowledge Bases with S3 Vectors storage using AWS CLI commands. This script creates all necessary infrastructure components including S3 buckets, vector stores, IAM roles, and the Knowledge Base itself.

## Prerequisites

- **AWS CLI v2.13.25 or later** - Required for `bedrock-agent` and `s3vectors` commands
- **PowerShell** - Script runs on Windows PowerShell
- **AWS Credentials** - Configured AWS profile or default credentials with appropriate permissions
- **Required Permissions**:
  - S3 bucket creation and management
  - S3 Vectors bucket and index creation
  - IAM role creation and policy management
  - Bedrock Knowledge Base creation
  - SSM Parameter Store write access
  - KMS key access (if using encryption)

## Features

- **Automated Infrastructure Creation**: Creates all required AWS resources in the correct order
- **S3 Vectors Support**: Uses AWS S3 Vectors for vector storage (requires AWS CLI v2.13.25+)
- **KMS Encryption**: Optional encryption for S3 buckets and vector stores
- **SSM Integration**: Publishes resource ARNs and names to AWS Systems Manager Parameter Store
- **Idempotent**: Safe to run multiple times (checks for existing resources)
- **Destroy Mode**: Complete cleanup of all created resources
- **DNS-Compliant Naming**: Automatically generates DNS-compliant resource names

## What Gets Created

### 1. S3 Documents Bucket
- Stores source documents for the Knowledge Base
- Optional KMS encryption (SSE-KMS)
- Versioning enabled
- Public access blocked
- Name format: `{project}-{environment}-bedrock-kb-{accountId}-{region}`

### 2. S3 Vectors Bucket + Index
- Vector bucket for storing embeddings
- Vector index with 1024 dimensions (Titan Embed Text v2)
- Cosine distance metric
- Optional KMS encryption
- Name format: `{project}-{environment}-bedrock-kb-vectors-{accountId}-{region}`

### 3. IAM Execution Role
- Trust policy allowing Bedrock service to assume the role
- Permissions for:
  - S3 bucket access (read/write)
  - Bedrock model invocation
  - KMS key access (if encryption enabled)
  - S3 Vectors operations
- Name format: `AmazonBedrockExecutionRoleForKnowledgeBase_{Project}_{Environment}_{slug}`

### 4. Bedrock Knowledge Base
- Vector-based Knowledge Base
- Configured with embedding model (default: Titan Embed Text v2)
- Linked to S3 Vectors storage
- Name format: `{Project}-{Environment}-{slug}-kb`

### 5. Data Source
- S3 data source pointing to documents bucket
- Configured with source prefix filter
- Name format: `{Project}-{Environment}-{slug}-kb-source`

### 6. SSM Parameters
All resource identifiers are published to SSM Parameter Store:
- `/connect/{Project}/{Environment}/bedrock/kb/bucket` - Documents bucket name
- `/connect/{Project}/{Environment}/bedrock/kb/vector-bucket` - Vector bucket name
- `/connect/{Project}/{Environment}/bedrock/kb/{slug}/index-arn` - Vector index ARN
- `/connect/{Project}/{Environment}/bedrock/kb/{slug}/arn` - Knowledge Base ARN

## Usage

### Deploy a Knowledge Base

```powershell
./deploy-bedrock-kb.ps1 `
  -Project "ofos-aws" `
  -Environment "test" `
  -SourcePrefix "ofos/faq" `
  -AwsProfile "ocfo_test"
```

### Deploy with Custom KMS Keys

```powershell
./deploy-bedrock-kb.ps1 `
  -Project "ofos-aws" `
  -Environment "test" `
  -SourcePrefix "ofos/faq" `
  -S3KmsKeyArn "arn:aws:kms:us-east-1:123456789012:key/abc123" `
  -DefaultKmsKeyArn "arn:aws:kms:us-east-1:123456789012:key/def456" `
  -AwsProfile "ocfo_test"
```

### Deploy with Custom Embedding Model

```powershell
./deploy-bedrock-kb.ps1 `
  -Project "ofos-aws" `
  -Environment "test" `
  -SourcePrefix "ofos/faq" `
  -EmbeddingModelArn "arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v1:0" `
  -AwsProfile "ocfo_test"
```

### Deploy to Different Region

```powershell
./deploy-bedrock-kb.ps1 `
  -Project "ofos-aws" `
  -Environment "test" `
  -SourcePrefix "ofos/faq" `
  -Region "us-west-2" `
  -AwsProfile "ocfo_test"
```

### Destroy a Knowledge Base

```powershell
./deploy-bedrock-kb.ps1 `
  -Project "ofos-aws" `
  -Environment "test" `
  -SourcePrefix "ofos/faq" `
  -AwsProfile "ocfo_test" `
  -Destroy
```

## Parameters

### Required Parameters

| Parameter | Type | Description |
|-----------|------|-------------|
| `-Project` | string | Project identifier (e.g., "ofos-aws") |
| `-Environment` | string | Environment name (e.g., "test", "prod") |
| `-SourcePrefix` | string | S3 prefix for documents (e.g., "ofos/faq") |

### Optional Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `-EmbeddingModelArn` | string | `arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v2:0` | Bedrock embedding model ARN |
| `-DefaultKmsKeyArn` | string | `""` | Default KMS key ARN (auto-detected from project/env) |
| `-S3KmsKeyArn` | string | `""` | S3 KMS key ARN (auto-detected from project/env) |
| `-IndexArn` | string | `""` | Existing vector index ARN (if not provided, creates new) |
| `-IndexName` | string | `""` | Custom vector index name (auto-generated if not provided) |
| `-Region` | string | `"us-east-1"` | AWS region for deployment |
| `-AwsProfile` | string | `""` | AWS CLI profile name |
| `-Destroy` | switch | `$false` | Enable destroy mode to remove all resources |

## KMS Key Configuration

The script supports KMS encryption in two ways:

### 1. Hardcoded Keys (Per Project)
Keys are hardcoded in the script for specific project/environment combinations:
- `OTR_AWS_TEST`
- `OFOS_AWS_TEST`
- `OFT_AWS_TEST`
- `OCIO_AWS_TEST`

### 2. Environment Variables
If not hardcoded, the script checks for environment variables:
- `{PROJECT}_{ENVIRONMENT}_S3_KMS_KEY_ARN`
- `{PROJECT}_{ENVIRONMENT}_DEFAULT_KMS_KEY_ARN`

Example:
```powershell
$env:OFOS_AWS_TEST_S3_KMS_KEY_ARN = "arn:aws:kms:us-east-1:123456789012:key/abc123"
$env:OFOS_AWS_TEST_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:us-east-1:123456789012:key/def456"
```

### 3. Command Line Parameters
Explicitly pass KMS keys via `-S3KmsKeyArn` and `-DefaultKmsKeyArn` parameters.

## Resource Naming

The script automatically generates DNS-compliant names for all resources:

- **S3 Buckets**: Lowercase, alphanumeric, hyphens only
- **IAM Roles**: Max 64 characters, alphanumeric and underscores
- **Knowledge Base**: Uses project, environment, and source prefix slug
- **Vector Index**: Max 63 characters, derived from project/environment/slug

## Destroy Mode

When `-Destroy` is specified, the script removes all resources in reverse order:

1. Deletes all data sources from Knowledge Base
2. Deletes Knowledge Base
3. Deletes S3 Vectors index
4. Deletes S3 Vectors bucket
5. Empties and deletes S3 documents bucket (including versions)
6. Deletes IAM role (removes policies first)
7. Deletes SSM parameters

**Note**: Destroy mode is idempotent - safe to run multiple times if resources are already deleted.

## Troubleshooting

### AWS CLI Version Too Old

**Error**: `AWS CLI version X.Y.Z is too old!`

**Solution**: Update AWS CLI to v2.13.25 or later:
```powershell
msiexec.exe /i https://awscli.amazonaws.com/AWSCLIV2.msi
```

### KMS Access Denied

**Error**: `AccessDeniedException` or `kms:GenerateDataKey`

**Solution**: 
- Ensure the IAM role/user has KMS permissions
- Check KMS key policy allows Bedrock service
- Script will fallback to SSE-S3 for vector bucket if KMS fails

### Bucket Already Exists in Wrong Region

**Error**: Bucket exists in different region

**Solution**: Script automatically detects and recreates bucket in correct region

### IAM Role Propagation Delay

**Error**: Role created but Bedrock can't assume it

**Solution**: Script waits 15 seconds after role creation for IAM propagation

## Examples

### Basic Deployment

```powershell
# Deploy Knowledge Base for OFOS project, test environment
./deploy-bedrock-kb.ps1 `
  -Project "ofos-aws" `
  -Environment "test" `
  -SourcePrefix "ofos/faq" `
  -AwsProfile "ocfo_test"
```

### Production Deployment with Encryption

```powershell
./deploy-bedrock-kb.ps1 `
  -Project "ofos-aws" `
  -Environment "prod" `
  -SourcePrefix "ofos/knowledge-base" `
  -S3KmsKeyArn "arn:aws:kms:us-east-1:123456789012:key/prod-s3-key" `
  -DefaultKmsKeyArn "arn:aws:kms:us-east-1:123456789012:key/prod-default-key" `
  -Region "us-east-1" `
  -AwsProfile "ocfo_prod"
```

### Using Existing Vector Index

```powershell
./deploy-bedrock-kb.ps1 `
  -Project "ofos-aws" `
  -Environment "test" `
  -SourcePrefix "ofos/faq" `
  -IndexArn "arn:aws:s3vectors:us-east-1:123456789012:index/bucket-name/index-name" `
  -AwsProfile "ocfo_test"
```

## Output

After successful deployment, the script outputs:

```
========================================
DONE! Summary:
  Documents bucket: {bucket-name}
  Vector bucket:    {vector-bucket-name}
  Vector index:     {index-name}
  Role:             {role-name}
  KB ID:            {kb-id}
  KB ARN:           {kb-arn}
  KB ARN SSM:       {ssm-parameter-path}
========================================
```

## Next Steps

After deployment:

1. **Upload Documents**: Upload your documents to the S3 documents bucket under the specified `SourcePrefix`
2. **Sync Data Source**: The Knowledge Base will automatically sync documents, or you can trigger a sync via AWS Console/CLI
3. **Use Knowledge Base**: Reference the KB ARN from SSM Parameter Store in your applications

## Related Resources

- [AWS Bedrock Knowledge Bases Documentation](https://docs.aws.amazon.com/bedrock/latest/userguide/knowledge-base.html)
- [AWS S3 Vectors Documentation](https://docs.aws.amazon.com/bedrock/latest/userguide/knowledge-base-s3vectors.html)
- [AWS CLI Bedrock Agent Commands](https://docs.aws.amazon.com/cli/latest/reference/bedrock-agent/)
