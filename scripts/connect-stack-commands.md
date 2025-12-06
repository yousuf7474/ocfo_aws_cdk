# CDK Commands for Connect Stack Deployment

## Quick Start - PowerShell Commands

### 1. Set Environment Variables

```powershell
# Common variables
$env:ENVIRONMENT = "dev"
$env:USE_KMS = "true"
$env:RETAIN_CONNECT_INSTANCE = "false"
$env:CODESTAR_CONNECTION_ARN = "arn:aws:codestar-connections:REGION:ACCOUNT_ID:connection/CONNECTION_ID"
$env:REPOSITORY_FULL_NAME = "owner/repo-name"
$env:REPOSITORY_BRANCH = "main"
$env:AWS_ACCOUNT_ID = "YOUR_ACCOUNT_ID"
$env:AWS_REGION = "us-east-1"
$env:CDK_DEFAULT_ACCOUNT = $env:AWS_ACCOUNT_ID
$env:CDK_DEFAULT_REGION = $env:AWS_REGION

# OTR instance KMS keys
$env:OTR_AWS_DEV_S3_KMS_KEY_ARN = "arn:aws:kms:REGION:ACCOUNT_ID:key/KEY-ID"
$env:OTR_AWS_DEV_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:REGION:ACCOUNT_ID:key/KEY-ID"

# OFOS instance KMS keys
$env:OFOS_AWS_DEV_S3_KMS_KEY_ARN = "arn:aws:kms:REGION:ACCOUNT_ID:key/KEY-ID"
$env:OFOS_AWS_DEV_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:REGION:ACCOUNT_ID:key/KEY-ID"

# OFT instance KMS keys
$env:OFT_AWS_DEV_S3_KMS_KEY_ARN = "arn:aws:kms:REGION:ACCOUNT_ID:key/KEY-ID"
$env:OFT_AWS_DEV_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:REGION:ACCOUNT_ID:key/KEY-ID"

# OCIO instance KMS keys
$env:OCIO_AWS_DEV_S3_KMS_KEY_ARN = "arn:aws:kms:REGION:ACCOUNT_ID:key/KEY-ID"
$env:OCIO_AWS_DEV_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:REGION:ACCOUNT_ID:key/KEY-ID"
```

### 2. Navigate to infra directory

```powershell
cd infra
```

### 3. Install dependencies

```powershell
python -m pip install -r requirements.txt
npm install -g aws-cdk@2
```

### 4. Bootstrap CDK (first time only)

```powershell
cdk bootstrap aws://$env:AWS_ACCOUNT_ID/$env:AWS_REGION
```

### 5. Synthesize CDK app

```powershell
cdk synth
```

### 6. Deploy all stacks

```powershell
cdk deploy --all --require-approval never
```

### 7. Deploy specific stack

```powershell
# Deploy OTR instance
cdk deploy otr-aws-dev-dev-pipeline --require-approval never

# Deploy OFOS instance
cdk deploy ofos-aws-dev-dev-pipeline --require-approval never

# Deploy OFT instance
cdk deploy oft-aws-dev-dev-pipeline --require-approval never

# Deploy OCIO instance
cdk deploy ocio-aws-dev-dev-pipeline --require-approval never
```

### 8. List stacks

```powershell
cdk list
```

### 9. Diff (see changes before deploying)

```powershell
cdk diff
```

### 10. Destroy stacks

```powershell
cdk destroy --all
```

## One-Liner Commands

### Full deployment in one go:

```powershell
cd infra; cdk synth; cdk deploy --all --require-approval never
```

### Deploy single instance:

```powershell
cd infra; cdk deploy otr-aws-dev-dev-pipeline --require-approval never
```

