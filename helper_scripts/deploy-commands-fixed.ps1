# CDK Deployment Commands with All Environment Variables (Fixed Version)
# Account: 451949150028
# Region: us-east-1
# Profile: scai_stage
# Environment: dev

# Fix jsii permission issues
$env:JSII_SILENCE_WARNING_DEPRECATED_NODE_VERSION = 'true'

# Set AWS Profile
$env:AWS_PROFILE = 'scai_stage'

# Set CDK Account and Region
$env:CDK_DEFAULT_ACCOUNT = '451949150028'
$env:CDK_DEFAULT_REGION = 'us-east-1'
$env:AWS_ACCOUNT_ID = '451949150028'
$env:AWS_REGION = 'us-east-1'

# Set Environment
$env:ENVIRONMENT = 'dev'

# Set CodeStar Connection and Repository
$env:CODESTAR_CONNECTION_ARN = 'arn:aws:codeconnections:us-east-1:451949150028:connection/f50e341b-423a-4057-a9a1-5de61fbe8768'
$env:REPOSITORY_FULL_NAME = 'yousuf7474/connect-project-cdk'
$env:REPOSITORY_BRANCH = 'dev'

# Set KMS Configuration
$env:USE_KMS = 'true'

# Set KMS Keys for OTR
$env:OTR_AWS_DEV_S3_KMS_KEY_ARN = 'arn:aws:kms:us-east-1:043037169024:key/71110c6c-2edc-4fe5-83d0-252d0fa53642'
$env:OTR_AWS_DEV_DEFAULT_KMS_KEY_ARN = 'arn:aws:kms:us-east-1:043037169024:key/6f21ef5b-c4f7-490e-8e01-6dff11eab7a9'

# Set KMS Keys for OFT
$env:OFT_AWS_DEV_S3_KMS_KEY_ARN = 'arn:aws:kms:us-east-1:043037169024:key/5ac5169a-6577-4301-815b-42a7dc26225f'
$env:OFT_AWS_DEV_DEFAULT_KMS_KEY_ARN = 'arn:aws:kms:us-east-1:043037169024:key/249a13fe-b3be-439c-b300-504c5663266b'

# Set KMS Keys for OFOS
$env:OFOS_AWS_DEV_S3_KMS_KEY_ARN = 'arn:aws:kms:us-east-1:043037169024:key/85b34905-a977-450e-9406-bad357b1a667'
$env:OFOS_AWS_DEV_DEFAULT_KMS_KEY_ARN = 'arn:aws:kms:us-east-1:043037169024:key/dbd06e27-53b1-4c88-a72f-8a172177c6a6'

# Set KMS Keys for OCIO
$env:OCIO_AWS_DEV_S3_KMS_KEY_ARN = 'arn:aws:kms:us-east-1:043037169024:key/9f20f06d-5cab-4732-89b7-f02a7eccb6d2'
$env:OCIO_AWS_DEV_DEFAULT_KMS_KEY_ARN = 'arn:aws:kms:us-east-1:043037169024:key/ff5d8709-f069-4e81-a6d1-5224af983389'

# Navigate to infra directory
Set-Location infra

Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "CDK Bootstrap" -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan
cdk bootstrap --profile scai_stage

Write-Host "`n=========================================" -ForegroundColor Cyan
Write-Host "CDK Synth" -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan
cdk synth --profile scai_stage

Write-Host "`n=========================================" -ForegroundColor Cyan
Write-Host "CDK Deploy (All Stacks)" -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan
cdk deploy --all --profile scai_stage --require-approval never

Write-Host "`n=========================================" -ForegroundColor Green
Write-Host "Deployment Complete!" -ForegroundColor Green
Write-Host "=========================================" -ForegroundColor Green

