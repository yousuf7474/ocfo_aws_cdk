<#
Deploy or Destroy a Bedrock Knowledge Base with S3 vectors using AWS CLI from PowerShell.
Creates:
- S3 bucket for documents (with optional KMS encryption)
- S3 Vectors vector bucket + index for vector storage
- IAM execution role for Bedrock KB
- Bedrock Knowledge Base with S3 vectors storage
- Data source pointing to the documents bucket
- Publishes KB ARN (and bucket/index info) to SSM

REQUIRES: AWS CLI v2.13.25 or later (for bedrock-agent and s3vectors commands)

Usage examples:
# Deploy:
./deploy-bedrock-kb.ps1 `
  -Project "ofos-aws" `
  -Environment "test" `
  -SourcePrefix "ofos/faq" `
  -AwsProfile "ocfo_test"

# Destroy:
./deploy-bedrock-kb.ps1 `
  -Project "ofos-aws" `
  -Environment "test" `
  -SourcePrefix "ofos/faq" `
  -AwsProfile "ocfo_test" `
  -Destroy
#>
param(
    [Parameter(Mandatory = $true)][string] $Project,
    [Parameter(Mandatory = $true)][string] $Environment,
    [Parameter(Mandatory = $true)][string] $SourcePrefix,
    [string] $EmbeddingModelArn = "arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v2:0",
    [string] $DefaultKmsKeyArn = "",
    [string] $S3KmsKeyArn = "",
    [string] $IndexArn = "",
    [string] $IndexName = "",
    [string] $Region = "us-east-1",
    [string] $AwsProfile = "",
    # Fixed role to assume (mirrors deploy-amazon-q-connect-domains.ps1)
    [string] $AssumeRoleArn = "arn:aws:iam::647132523552:role/cdk-hnb659fds-cfn-exec-role-647132523552-us-east-1",
    [switch] $Destroy
)

$ErrorActionPreference = "Stop"

# If a role is provided, assume it and export temporary credentials for all subsequent AWS CLI calls.
if (-not [string]::IsNullOrWhiteSpace($AssumeRoleArn)) {
    Write-Host "Assuming role: $AssumeRoleArn" -ForegroundColor Cyan
    $sessionName = "DeployBedrockKb-$(Get-Date -Format 'yyyyMMddHHmmss')"
    $assumeCmd = "aws sts assume-role --role-arn `"$AssumeRoleArn`" --role-session-name `"$sessionName`""
    if ($AwsProfile) { $assumeCmd += " --profile $AwsProfile" }
    if ($Region) { $assumeCmd += " --region $Region" }

    # Run via cmd to avoid NativeCommandError when AWS CLI writes to stderr
    $oldErrAction = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"
    $assumeOut = & cmd /c "$assumeCmd 2>&1"
    $exitCode = $LASTEXITCODE
    $ErrorActionPreference = $oldErrAction

    if ($exitCode -ne 0) {
        Write-Host "ERROR: Failed to assume role (exit $exitCode): $assumeOut" -ForegroundColor Red
        exit 1
    }
    try {
        $assumed = $assumeOut | ConvertFrom-Json
        $env:AWS_ACCESS_KEY_ID = $assumed.Credentials.AccessKeyId
        $env:AWS_SECRET_ACCESS_KEY = $assumed.Credentials.SecretAccessKey
        $env:AWS_SESSION_TOKEN = $assumed.Credentials.SessionToken
        Write-Host "Assumed role credentials set. Expires: $($assumed.Credentials.Expiration)" -ForegroundColor Green
    } catch {
        Write-Host "ERROR: Could not parse assume-role response." -ForegroundColor Red
        exit 1
    }
}

# Helper to run AWS CLI with profile/region
function Run-Aws {
    param([string]$ArgsLine, [switch]$IgnoreError)
    $cmd = "aws $ArgsLine"
    if ($AwsProfile) { $cmd = "$cmd --profile $AwsProfile" }
    if ($Region) { $cmd = "$cmd --region $Region" }
    Write-Host "==> $cmd" -ForegroundColor Cyan
    if ($IgnoreError) {
        $oldErrorAction = $ErrorActionPreference
        $ErrorActionPreference = "SilentlyContinue"
        $out = & cmd /c "$cmd 2>&1"
        $exitCode = $LASTEXITCODE
        $ErrorActionPreference = $oldErrorAction
        $global:LASTEXITCODE = $exitCode
        return $out
    } else {
        $out = Invoke-Expression $cmd
        if ($LASTEXITCODE -ne 0) {
            throw "AWS CLI command failed with exit code $LASTEXITCODE"
        }
        return $out
    }
}

# Check AWS CLI version supports bedrock-agent (requires v2.13.25+)
Write-Host "Checking AWS CLI version..." -ForegroundColor Green
$versionOut = (aws --version 2>&1) -join ""
Write-Host "AWS CLI: $versionOut" -ForegroundColor Yellow

if ($versionOut -match "aws-cli/(\d+)\.(\d+)\.(\d+)") {
    $major = [int]$Matches[1]
    $minor = [int]$Matches[2]
    $patch = [int]$Matches[3]
    $versionOk = ($major -gt 2) -or ($major -eq 2 -and $minor -gt 13) -or ($major -eq 2 -and $minor -eq 13 -and $patch -ge 25)
    if (-not $versionOk) {
        Write-Host "" -ForegroundColor Red
        Write-Host "ERROR: AWS CLI version $major.$minor.$patch is too old!" -ForegroundColor Red
        Write-Host "Bedrock Agent and S3 Vectors commands require AWS CLI v2.13.25 or later." -ForegroundColor Red
        Write-Host "" -ForegroundColor Red
        Write-Host "To update AWS CLI on Windows, run:" -ForegroundColor Yellow
        Write-Host "  msiexec.exe /i https://awscli.amazonaws.com/AWSCLIV2.msi" -ForegroundColor Cyan
        Write-Host "" -ForegroundColor Yellow
        Write-Host "Or download manually from: https://aws.amazon.com/cli/" -ForegroundColor Yellow
        exit 1
    }
    Write-Host "AWS CLI version OK ($major.$minor.$patch >= 2.13.25)" -ForegroundColor Green
} else {
    Write-Host "WARNING: Could not parse AWS CLI version. Proceeding anyway..." -ForegroundColor Yellow
}

# DNS-compliant name builder
function Get-DnsCompliantName {
    param([string[]]$Parts, [int]$MaxLength = 63)
    $flattened = @()
    foreach ($raw in $Parts) {
        if (-not $raw) { continue }
        $normalized = $raw.Trim().ToLower() -replace "[^a-z0-9-]", "-"
        $normalized = $normalized -replace "-{2,}", "-"
        $normalized = $normalized.Trim("-")
        if ($normalized) { $flattened += $normalized }
    }
    $name = ($flattened -join "-").Trim("-")
    if (-not $name) { $name = "bucket" }
    if (-not ($name[0] -match "[a-z0-9]")) { $name = "a$name" }
    if ($name.Length -gt $MaxLength) { $name = $name.Substring(0, $MaxLength).TrimEnd("-") }
    while ($name.Length -lt 3) { $name = "${name}a" }
    return $name
}

# Get account ID
Write-Host "Getting AWS account ID..." -ForegroundColor Green
$callerIdentity = Run-Aws "sts get-caller-identity" | ConvertFrom-Json
$AccountId = $callerIdentity.Account
Write-Host "Account ID: $AccountId" -ForegroundColor Yellow

########################################
# DESTROY MODE - Clean up all resources
########################################
if ($Destroy) {
    Write-Host "`n========================================" -ForegroundColor Red
    Write-Host "DESTROY MODE - Removing all resources" -ForegroundColor Red
    Write-Host "========================================`n" -ForegroundColor Red

    $slug = $SourcePrefix.Split('/')[0]
    
    # Derive resource names (same as deploy)
    $bucketName = Get-DnsCompliantName -Parts @($Project, $Environment, "bedrock-kb", $AccountId, $Region)
    $vectorBucketName = Get-DnsCompliantName -Parts @($Project, $Environment, "bedrock-kb-vectors", $AccountId, $Region)
    if (-not $IndexName) {
        $IndexName = Get-DnsCompliantName -Parts @($Project, $Environment, $slug, "idx") -MaxLength 63
    }
    $rolePrefix = "AmazonBedrockExecutionRoleForKnowledgeBase_"
    $roleSuffix = "${Project}_${Environment}_${slug}" -replace "[^A-Za-z0-9_]", "_"
    $roleName = "${rolePrefix}${roleSuffix}"
    if ($roleName.Length -gt 64) { $roleName = $roleName.Substring(0, 64).TrimEnd("_") }
    $kbName = "$Project-$Environment-$slug-kb"

    Write-Host "Resources to delete:" -ForegroundColor Yellow
    Write-Host "  KB Name:          $kbName" -ForegroundColor White
    Write-Host "  Documents bucket: $bucketName" -ForegroundColor White
    Write-Host "  Vector bucket:    $vectorBucketName" -ForegroundColor White
    Write-Host "  Vector index:     $IndexName" -ForegroundColor White
    Write-Host "  Role:             $roleName" -ForegroundColor White
    Write-Host ""

    # 1) Delete Bedrock Knowledge Base (and its data sources)
    Write-Host "Looking for Knowledge Base: $kbName..." -ForegroundColor Green
    $kbListJson = Run-Aws "bedrock-agent list-knowledge-bases --max-results 100 --output json" -IgnoreError
    $kbId = $null
    if ($LASTEXITCODE -eq 0 -and $kbListJson) {
        try {
            $kbList = $kbListJson | ConvertFrom-Json
            foreach ($kb in $kbList.knowledgeBaseSummaries) {
                if ($kb.name -eq $kbName) {
                    $kbId = $kb.knowledgeBaseId
                    break
                }
            }
        } catch { }
    }

    if ($kbId) {
        Write-Host "Found KB: $kbId - Deleting data sources first..." -ForegroundColor Yellow
        
        # List and delete all data sources
        $dsListJson = Run-Aws "bedrock-agent list-data-sources --knowledge-base-id $kbId --max-results 100 --output json" -IgnoreError
        if ($LASTEXITCODE -eq 0 -and $dsListJson) {
            try {
                $dsList = $dsListJson | ConvertFrom-Json
                foreach ($ds in $dsList.dataSourceSummaries) {
                    Write-Host "  Deleting data source: $($ds.dataSourceId)..." -ForegroundColor Yellow
                    Run-Aws "bedrock-agent delete-data-source --knowledge-base-id $kbId --data-source-id $($ds.dataSourceId)" -IgnoreError | Out-Null
                }
            } catch { }
        }
        
        Write-Host "Deleting Knowledge Base: $kbId..." -ForegroundColor Yellow
        Run-Aws "bedrock-agent delete-knowledge-base --knowledge-base-id $kbId" -IgnoreError | Out-Null
        if ($LASTEXITCODE -eq 0) {
            Write-Host "Deleted Knowledge Base: $kbId" -ForegroundColor Green
        } else {
            Write-Host "WARNING: Failed to delete Knowledge Base (may not exist or already deleted)" -ForegroundColor Yellow
        }
    } else {
        Write-Host "Knowledge Base not found: $kbName (may already be deleted)" -ForegroundColor Yellow
    }

    # 2) Delete S3 Vectors index
    Write-Host "Deleting S3 Vectors index: $IndexName..." -ForegroundColor Green
    $idxListJson = Run-Aws "s3vectors list-indexes --vector-bucket-name $vectorBucketName --prefix $IndexName --max-items 10 --output json" -IgnoreError
    if ($LASTEXITCODE -eq 0 -and $idxListJson) {
        try {
            $idxList = $idxListJson | ConvertFrom-Json
            foreach ($idx in $idxList.indexes) {
                if ($idx.indexName -eq $IndexName) {
                    Write-Host "  Deleting index: $($idx.indexName)..." -ForegroundColor Yellow
                    Run-Aws "s3vectors delete-index --vector-bucket-name $vectorBucketName --index-name $($idx.indexName)" -IgnoreError | Out-Null
                    if ($LASTEXITCODE -eq 0) {
                        Write-Host "  Deleted index: $($idx.indexName)" -ForegroundColor Green
                    }
                }
            }
        } catch { }
    } else {
        Write-Host "Vector index not found or already deleted" -ForegroundColor Yellow
    }

    # 3) Delete S3 Vectors bucket
    Write-Host "Deleting S3 Vectors bucket: $vectorBucketName..." -ForegroundColor Green
    # First ensure all indexes are deleted (wait a moment for index deletion to propagate)
    Start-Sleep -Seconds 5
    Run-Aws "s3vectors delete-vector-bucket --vector-bucket-name $vectorBucketName" -IgnoreError | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Host "Deleted S3 Vectors bucket: $vectorBucketName" -ForegroundColor Green
    } else {
        Write-Host "WARNING: Failed to delete vector bucket (may not exist, have indexes, or already deleted)" -ForegroundColor Yellow
    }

    # 4) Delete S3 documents bucket (must empty first)
    Write-Host "Emptying and deleting S3 documents bucket: $bucketName..." -ForegroundColor Green
    $headResult = Run-Aws "s3api head-bucket --bucket $bucketName" -IgnoreError
    if ($LASTEXITCODE -eq 0) {
        Write-Host "  Emptying bucket..." -ForegroundColor Yellow
        Run-Aws "s3 rm s3://$bucketName --recursive" -IgnoreError | Out-Null
        
        # Delete all object versions (for versioned buckets)
        Write-Host "  Deleting object versions..." -ForegroundColor Yellow
        $versionsJson = Run-Aws "s3api list-object-versions --bucket $bucketName --output json" -IgnoreError
        if ($LASTEXITCODE -eq 0 -and $versionsJson) {
            try {
                $versions = $versionsJson | ConvertFrom-Json
                foreach ($v in $versions.Versions) {
                    Run-Aws "s3api delete-object --bucket $bucketName --key `"$($v.Key)`" --version-id `"$($v.VersionId)`"" -IgnoreError | Out-Null
                }
                foreach ($dm in $versions.DeleteMarkers) {
                    Run-Aws "s3api delete-object --bucket $bucketName --key `"$($dm.Key)`" --version-id `"$($dm.VersionId)`"" -IgnoreError | Out-Null
                }
            } catch { }
        }
        
        Write-Host "  Deleting bucket..." -ForegroundColor Yellow
        Run-Aws "s3api delete-bucket --bucket $bucketName" -IgnoreError | Out-Null
        if ($LASTEXITCODE -eq 0) {
            Write-Host "Deleted S3 bucket: $bucketName" -ForegroundColor Green
        } else {
            Write-Host "WARNING: Failed to delete bucket (may have remaining objects)" -ForegroundColor Yellow
        }
    } else {
        Write-Host "S3 bucket not found: $bucketName (may already be deleted)" -ForegroundColor Yellow
    }

    # 5) Delete IAM role (must delete inline policies first)
    Write-Host "Deleting IAM role: $roleName..." -ForegroundColor Green
    $roleResult = Run-Aws "iam get-role --role-name $roleName" -IgnoreError
    if ($LASTEXITCODE -eq 0 -and $roleResult -and $roleResult -notmatch "NoSuchEntity") {
        # Delete inline policies
        Write-Host "  Deleting inline policies..." -ForegroundColor Yellow
        $policiesJson = Run-Aws "iam list-role-policies --role-name $roleName --output json" -IgnoreError
        if ($LASTEXITCODE -eq 0 -and $policiesJson) {
            try {
                $policies = $policiesJson | ConvertFrom-Json
                foreach ($policyName in $policies.PolicyNames) {
                    Run-Aws "iam delete-role-policy --role-name $roleName --policy-name $policyName" -IgnoreError | Out-Null
                }
            } catch { }
        }
        
        # Detach managed policies
        Write-Host "  Detaching managed policies..." -ForegroundColor Yellow
        $attachedJson = Run-Aws "iam list-attached-role-policies --role-name $roleName --output json" -IgnoreError
        if ($LASTEXITCODE -eq 0 -and $attachedJson) {
            try {
                $attached = $attachedJson | ConvertFrom-Json
                foreach ($policy in $attached.AttachedPolicies) {
                    Run-Aws "iam detach-role-policy --role-name $roleName --policy-arn $($policy.PolicyArn)" -IgnoreError | Out-Null
                }
            } catch { }
        }
        
        # Delete the role
        Run-Aws "iam delete-role --role-name $roleName" -IgnoreError | Out-Null
        if ($LASTEXITCODE -eq 0) {
            Write-Host "Deleted IAM role: $roleName" -ForegroundColor Green
        } else {
            Write-Host "WARNING: Failed to delete role" -ForegroundColor Yellow
        }
    } else {
        Write-Host "IAM role not found: $roleName (may already be deleted)" -ForegroundColor Yellow
    }

    # 6) Delete SSM parameters
    Write-Host "Deleting SSM parameters..." -ForegroundColor Green
    $ssmParams = @(
        "/connect/$Project/$Environment/bedrock/kb/bucket",
        "/connect/$Project/$Environment/bedrock/kb/vector-bucket",
        "/connect/$Project/$Environment/bedrock/kb/$slug/index-arn",
        "/connect/$Project/$Environment/bedrock/kb/$slug/arn"
    )
    foreach ($param in $ssmParams) {
        Run-Aws "ssm delete-parameter --name `"$param`"" -IgnoreError | Out-Null
        if ($LASTEXITCODE -eq 0) {
            Write-Host "  Deleted: $param" -ForegroundColor Green
        }
    }

    Write-Host "`n========================================" -ForegroundColor Green
    Write-Host "DESTROY COMPLETE!" -ForegroundColor Green
    Write-Host "========================================`n" -ForegroundColor Green
    exit 0
}

# Hardcoded KMS keys per project (fallback if not passed as parameters)
$kmsKeys = @{
    "OTR_AWS_TEST" = @{
        S3 = "arn:aws:kms:us-east-1:061051261798:key/de49148d-bd92-4340-9ddd-864f40c9eb29"
        Default = "arn:aws:kms:us-east-1:061051261798:key/0465b6a9-86ca-4720-958f-b0940c825521"
    }
    "OFOS_AWS_TEST" = @{
        S3 = "arn:aws:kms:us-east-1:061051261798:key/adeec607-34a4-466e-a799-5b915b8b8345"
        Default = "arn:aws:kms:us-east-1:061051261798:key/9e6ce2d8-0460-407d-b076-cf9f40cba74a"
    }
    "OFT_AWS_TEST" = @{
        S3 = "arn:aws:kms:us-east-1:061051261798:key/8d06f4d3-fc10-45df-9e64-961059f44eae"
        Default = "arn:aws:kms:us-east-1:061051261798:key/6a187304-bad7-4d9a-9b24-75e6f9d5618f"
    }
    "OCIO_AWS_TEST" = @{
        S3 = "arn:aws:kms:us-east-1:061051261798:key/cdf2375d-caea-4571-af1c-623ce31c62c1"
        Default = "arn:aws:kms:us-east-1:061051261798:key/f2a5f8d3-9cdd-4db2-8ec5-b693b419d854"
    }
}

# Derive per-project key (e.g., OCIO_AWS_TEST)
$envPrefix = ($Project + "-" + $Environment).Replace("-", "_").ToUpper()

# Get KMS keys from hardcoded values or environment variables
if (-not $S3KmsKeyArn) {
    if ($kmsKeys.ContainsKey($envPrefix)) {
        $S3KmsKeyArn = $kmsKeys[$envPrefix].S3
    } else {
        $S3KmsKeyArn = [System.Environment]::GetEnvironmentVariable("${envPrefix}_S3_KMS_KEY_ARN")
    }
}
if (-not $DefaultKmsKeyArn) {
    if ($kmsKeys.ContainsKey($envPrefix)) {
        $DefaultKmsKeyArn = $kmsKeys[$envPrefix].Default
    } else {
        $DefaultKmsKeyArn = [System.Environment]::GetEnvironmentVariable("${envPrefix}_DEFAULT_KMS_KEY_ARN")
    }
}
Write-Host "S3 KMS Key: $S3KmsKeyArn" -ForegroundColor Yellow
Write-Host "Default KMS Key: $DefaultKmsKeyArn" -ForegroundColor Yellow

########################################
# 1) STANDARD S3 BUCKET FOR DOCUMENTS
########################################

$bucketName = Get-DnsCompliantName -Parts @($Project, $Environment, "bedrock-kb", $AccountId, $Region)
$bucketArn  = "arn:aws:s3:::$bucketName"
Write-Host "Documents bucket name: $bucketName" -ForegroundColor Yellow

# Check/create documents bucket
Write-Host "Checking if documents bucket exists..." -ForegroundColor Green
$bucketExists = $false
$headResult = Run-Aws "s3api head-bucket --bucket $bucketName" -IgnoreError
if ($LASTEXITCODE -eq 0) {
    $bucketExists = $true
    Write-Host "Documents bucket already exists: $bucketName" -ForegroundColor Yellow
    $bucketLocation = Run-Aws "s3api get-bucket-location --bucket $bucketName --output text" -IgnoreError
    if ($bucketLocation -eq "None" -or [string]::IsNullOrWhiteSpace($bucketLocation)) {
        $bucketLocation = "us-east-1"
    }
    Write-Host "Documents bucket location: $bucketLocation" -ForegroundColor Yellow
    if ($bucketLocation -ne $Region) {
        Write-Host "WARNING: Documents bucket is in region '$bucketLocation' but KB is being created in '$Region'" -ForegroundColor Red
        Write-Host "Deleting and recreating documents bucket in correct region..." -ForegroundColor Yellow
        Run-Aws "s3 rm s3://$bucketName --recursive" -IgnoreError | Out-Null
        Run-Aws "s3api delete-bucket --bucket $bucketName" -IgnoreError | Out-Null
        $bucketExists = $false
    }
} else {
    Write-Host "Documents bucket does not exist, creating..." -ForegroundColor Green
}

if (-not $bucketExists) {
    if ($Region -eq "us-east-1") {
        Run-Aws "s3api create-bucket --bucket $bucketName" | Out-Null
    } else {
        Run-Aws "s3api create-bucket --bucket $bucketName --create-bucket-configuration LocationConstraint=$Region" | Out-Null
    }

    if ($S3KmsKeyArn) {
        $encryptionConfig = @{
            Rules = @(
                @{
                    ApplyServerSideEncryptionByDefault = @{
                        SSEAlgorithm   = "aws:kms"
                        KMSMasterKeyID = $S3KmsKeyArn
                    }
                    BucketKeyEnabled = $true
                }
            )
        } | ConvertTo-Json -Depth 5
        
        $encJsonPath = [IO.Path]::GetTempFileName()
        # Write without UTF-8 BOM so aws cli file:// parsing works
        Set-Content -Path $encJsonPath -Value $encryptionConfig -Encoding ASCII -NoNewline
        
        Run-Aws "s3api put-bucket-encryption --bucket $bucketName --server-side-encryption-configuration file://$encJsonPath" | Out-Null
        Remove-Item $encJsonPath -Force
    }

    Run-Aws "s3api put-public-access-block --bucket $bucketName --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true" | Out-Null
    Run-Aws "s3api put-bucket-versioning --bucket $bucketName --versioning-configuration Status=Enabled" | Out-Null
    Write-Host "Created documents bucket: $bucketName" -ForegroundColor Green
}

# Publish documents bucket name to SSM
$bucketParamPath = "/connect/$Project/$Environment/bedrock/kb/bucket"
Run-Aws "ssm put-parameter --name `"$bucketParamPath`" --type String --overwrite --value `"$bucketName`"" | Out-Null
Write-Host "Published documents bucket name to SSM: $bucketParamPath" -ForegroundColor Green

########################################
# 2) S3 VECTORS BUCKET + INDEX (VECTOR STORE)
########################################

# Vector bucket name (separate S3 Vectors namespace)
$vectorBucketName = Get-DnsCompliantName -Parts @($Project, $Environment, "bedrock-kb-vectors", $AccountId, $Region)
$vectorBucketArn  = "arn:aws:s3vectors:${Region}:${AccountId}:bucket/$vectorBucketName"
Write-Host "Vector bucket name: $vectorBucketName" -ForegroundColor Yellow

# Check if vector bucket exists (s3vectors list-vector-buckets)
$vectorBucketExists = $false
$vecBucketsJson = Run-Aws "s3vectors list-vector-buckets --prefix $vectorBucketName --output json" -IgnoreError
if ($LASTEXITCODE -eq 0 -and $vecBucketsJson) {
    try {
        $vecBuckets = $vecBucketsJson | ConvertFrom-Json
        foreach ($vb in $vecBuckets.vectorBuckets) {
            if ($vb.vectorBucketName -eq $vectorBucketName) {
                $vectorBucketExists = $true
                if ($vb.vectorBucketArn) {
                    $vectorBucketArn = $vb.vectorBucketArn
                }
                break
            }
        }
    } catch {
        # ignore parse errors, will treat as not existing
    }
}

if (-not $vectorBucketExists) {
    Write-Host "Vector bucket does not exist, creating..." -ForegroundColor Green

    if ($S3KmsKeyArn) {
        # Try to create vector bucket with SSE-KMS using S3 KMS key
        $vecBucketPayload = @"
{
    "vectorBucketName": "$vectorBucketName",
    "encryptionConfiguration": {
        "sseType": "aws:kms",
        "kmsKeyArn": "$S3KmsKeyArn"
    }
}
"@
        $vecBucketJsonPath = [IO.Path]::GetTempFileName()
        Set-Content -Path $vecBucketJsonPath -Value $vecBucketPayload -Encoding ASCII -NoNewline

        $vecOut = Run-Aws "s3vectors create-vector-bucket --cli-input-json file://$vecBucketJsonPath" -IgnoreError
        $exit = $LASTEXITCODE
        Remove-Item $vecBucketJsonPath -Force

        if ($exit -ne 0) {
            if ($vecOut -match "AccessDeniedException" -or $vecOut -match "kms:GenerateDataKey") {
                Write-Host "WARNING: KMS denied GenerateDataKey for vector bucket using key $S3KmsKeyArn" -ForegroundColor Yellow
                Write-Host "         Falling back to AWS-managed encryption (SSE-S3) for the vector bucket." -ForegroundColor Yellow

                # Fallback: create vector bucket with default SSE-S3
                Run-Aws "s3vectors create-vector-bucket --vector-bucket-name $vectorBucketName" | Out-Null
            } else {
                Write-Host "ERROR: s3vectors create-vector-bucket failed: $vecOut" -ForegroundColor Red
                throw "Failed to create S3 Vectors bucket"
            }
        }
    } else {
        # No custom KMS key provided -> default SSE-S3
        Run-Aws "s3vectors create-vector-bucket --vector-bucket-name $vectorBucketName" | Out-Null
    }

    Write-Host "Created vector bucket: $vectorBucketName" -ForegroundColor Green
}

# Publish vector bucket name to SSM (optional)
$vectorBucketNameParamPath = "/connect/$Project/$Environment/bedrock/kb/vector-bucket"
Run-Aws "ssm put-parameter --name `"$vectorBucketNameParamPath`" --type String --overwrite --value `"$vectorBucketName`"" | Out-Null
Write-Host "Published vector bucket name to SSM: $vectorBucketNameParamPath" -ForegroundColor Green

# Ensure we have a vector index (if IndexArn not passed in)
if (-not $IndexArn) {
    if (-not $IndexName) {
        # Derive default index name (<=63 chars)
        $IndexName = Get-DnsCompliantName -Parts @($Project, $Environment, $SourcePrefix.Split('/')[0], "idx") -MaxLength 63
    }
    Write-Host "Vector index name: $IndexName" -ForegroundColor Yellow

    $indexExists = $false
    $idxListJson = Run-Aws "s3vectors list-indexes --vector-bucket-name $vectorBucketName --prefix $IndexName --max-items 10 --output json" -IgnoreError
    if ($LASTEXITCODE -eq 0 -and $idxListJson) {
        try {
            $idxList = $idxListJson | ConvertFrom-Json
            foreach ($idx in $idxList.indexes) {
                if ($idx.indexName -eq $IndexName) {
                    $indexExists = $true
                    $IndexArn = $idx.indexArn
                    break
                }
            }
        } catch {
            # ignore parse errors
        }
    }

    if (-not $indexExists) {
        Write-Host "Vector index does not exist, creating..." -ForegroundColor Green
        # Titan embed text v2 outputs 1024-dim float32 embeddings; cosine distance is recommended
        Run-Aws "s3vectors create-index --vector-bucket-name $vectorBucketName --index-name $IndexName --data-type float32 --dimension 1024 --distance-metric cosine" | Out-Null

        # Fetch ARN
        $idxListJson2 = Run-Aws "s3vectors list-indexes --vector-bucket-name $vectorBucketName --prefix $IndexName --max-items 1 --output json" -IgnoreError
        if ($LASTEXITCODE -eq 0 -and $idxListJson2) {
            try {
                $idxList2 = $idxListJson2 | ConvertFrom-Json
                if ($idxList2.indexes.Count -gt 0) {
                    $IndexArn = $idxList2.indexes[0].indexArn
                }
            } catch {
                # ignore
            }
        }

        Write-Host "Created vector index: $IndexName" -ForegroundColor Green
    }
}

if (-not $IndexArn) {
    Write-Host "ERROR: Unable to determine S3 Vectors index ARN" -ForegroundColor Red
    exit 1
}
Write-Host "Vector index ARN: $IndexArn" -ForegroundColor Yellow

# Publish index ARN to SSM (optional)
$indexArnParamPath = "/connect/$Project/$Environment/bedrock/kb/$($SourcePrefix.Split('/')[0])/index-arn"
Run-Aws "ssm put-parameter --name `"$indexArnParamPath`" --type String --overwrite --value `"$IndexArn`"" | Out-Null
Write-Host "Published index ARN to SSM: $indexArnParamPath" -ForegroundColor Green

########################################
# 3) IAM ROLE FOR KNOWLEDGE BASE
########################################

$slug = $SourcePrefix.Split('/')[0]
$rolePrefix = "AmazonBedrockExecutionRoleForKnowledgeBase_"
$roleSuffix = "${Project}_${Environment}_${slug}" -replace "[^A-Za-z0-9_]", "_"
$roleName = "${rolePrefix}${roleSuffix}"
if ($roleName.Length -gt 64) { $roleName = $roleName.Substring(0, 64).TrimEnd("_") }
Write-Host "KB execution role name: $roleName" -ForegroundColor Yellow

$roleArn = ""
$roleExists = $false
$roleResult = Run-Aws "iam get-role --role-name $roleName" -IgnoreError
if ($LASTEXITCODE -eq 0 -and $roleResult -and $roleResult -notmatch "NoSuchEntity") {
    try {
        $roleOut = $roleResult | ConvertFrom-Json
        $roleArn = $roleOut.Role.Arn
        if ($roleArn) {
            $roleExists = $true
            Write-Host "Role already exists: $roleArn" -ForegroundColor Yellow
        }
    } catch {
    }
}
if (-not $roleExists) {
    Write-Host "Role does not exist, creating..." -ForegroundColor Green
}

if (-not $roleExists) {
    $trustPolicy = @"
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Principal": {
                "Service": "bedrock.amazonaws.com"
            },
            "Action": "sts:AssumeRole",
            "Condition": {
                "StringEquals": {
                    "aws:SourceAccount": "$AccountId"
                }
            }
        }
    ]
}
"@
    $trustJsonPath = [IO.Path]::GetTempFileName()
    Set-Content -Path $trustJsonPath -Value $trustPolicy -Encoding ASCII -NoNewline

    Write-Host "Trust policy:" -ForegroundColor Gray
    Write-Host $trustPolicy -ForegroundColor Gray

    $roleOut = Run-Aws "iam create-role --role-name $roleName --assume-role-policy-document file://$trustJsonPath --description `"Execution role for Bedrock KB $Project-$Environment-$slug`"" | ConvertFrom-Json
    $roleArn = $roleOut.Role.Arn
    Remove-Item $trustJsonPath -Force
    Write-Host "Created role: $roleArn" -ForegroundColor Green

    $kmsStatement = ""
    if ($S3KmsKeyArn) {
        $kmsStatement = @"
,
        {
            "Sid": "KMSAccess",
            "Effect": "Allow",
            "Action": [
                "kms:Decrypt",
                "kms:DescribeKey",
                "kms:Encrypt",
                "kms:GenerateDataKey",
                "kms:GenerateDataKeyWithoutPlaintext"
            ],
            "Resource": "$S3KmsKeyArn"
        }
"@
    }

    $s3vectorsStatement = ""
    if ($IndexArn) {
        $s3vectorsStatement = @"
,
        {
            "Sid": "S3VectorsAccess",
            "Effect": "Allow",
            "Action": "s3vectors:*",
            "Resource": [
                "$IndexArn",
                "$vectorBucketArn"
            ]
        }
"@
    }

    $inlinePolicy = @"
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Sid": "S3Access",
            "Effect": "Allow",
            "Action": [
                "s3:GetObject",
                "s3:ListBucket",
                "s3:GetBucketLocation",
                "s3:GetObjectVersion",
                "s3:PutObject",
                "s3:DeleteObject"
            ],
            "Resource": [
                "$bucketArn",
                "$bucketArn/*"
            ]
        },
        {
            "Sid": "BedrockModelAccess",
            "Effect": "Allow",
            "Action": [
                "bedrock:InvokeModel",
                "bedrock:InvokeModelWithResponseStream"
            ],
            "Resource": "arn:aws:bedrock:${Region}::foundation-model/*"
        }$kmsStatement$s3vectorsStatement
    ]
}
"@
    $policyJsonPath = [IO.Path]::GetTempFileName()
    Set-Content -Path $policyJsonPath -Value $inlinePolicy -Encoding ASCII -NoNewline
    Run-Aws "iam put-role-policy --role-name $roleName --policy-name BedrockKbAccess --policy-document file://$policyJsonPath" | Out-Null
    Remove-Item $policyJsonPath -Force
    Write-Host "Attached inline policy to role" -ForegroundColor Green

    Write-Host "Waiting 15 seconds for IAM role propagation..." -ForegroundColor Yellow
    Start-Sleep -Seconds 15
}

if (-not $roleArn) {
    Write-Host "ERROR: Failed to create or retrieve role ARN" -ForegroundColor Red
    exit 1
}

########################################
# 4) CREATE KNOWLEDGE BASE
########################################

$kbName = "$Project-$Environment-$slug-kb"
Write-Host "KB name: $kbName" -ForegroundColor Yellow

# Optional index config for s3VectorsConfiguration
# NOTE: Bedrock does NOT allow both indexArn and indexName at the same time.
$indexFields = ""
if ($IndexArn) {
    # Prefer ARN if we have it; do NOT send indexName in this case
    $indexFields = ",`n            `"indexArn`": `"$IndexArn`""
} elseif ($IndexName) {
    # Only fall back to name when ARN is not known
    $indexFields = ",`n            `"indexName`": `"$IndexName`""
}

$kbPayload = @"
{
    "name": "$kbName",
    "roleArn": "$roleArn",
    "knowledgeBaseConfiguration": {
        "type": "VECTOR",
        "vectorKnowledgeBaseConfiguration": {
            "embeddingModelArn": "$EmbeddingModelArn"
        }
    },
    "storageConfiguration": {
        "type": "S3_VECTORS",
        "s3VectorsConfiguration": {
            "vectorBucketArn": "$vectorBucketArn"$indexFields
        }
    }
}
"@

Write-Host "KB Payload:" -ForegroundColor Cyan
Write-Host $kbPayload -ForegroundColor Gray

$kbJsonPath = [IO.Path]::GetTempFileName()
Set-Content -Path $kbJsonPath -Value $kbPayload -Encoding ASCII -NoNewline

Write-Host "Creating Bedrock Knowledge Base..." -ForegroundColor Green
$kbOut = Run-Aws "bedrock-agent create-knowledge-base --cli-input-json file://$kbJsonPath" | ConvertFrom-Json
$kbId  = $kbOut.knowledgeBase.knowledgeBaseId
$kbArn = $kbOut.knowledgeBase.knowledgeBaseArn
Write-Host "Created KB: $kbId" -ForegroundColor Green
Write-Host "KB ARN: $kbArn" -ForegroundColor Green
Remove-Item $kbJsonPath -Force

########################################
# 5) CREATE DATA SOURCE (DOCUMENTS BUCKET)
########################################

$dsPayload = @"
{
    "knowledgeBaseId": "$kbId",
    "name": "$kbName-source",
    "description": "Documents for $kbName",
    "dataSourceConfiguration": {
        "type": "S3",
        "s3Configuration": {
            "bucketArn": "$bucketArn",
            "inclusionPrefixes": ["$SourcePrefix"]
        }
    }
}
"@

$dsJsonPath = [IO.Path]::GetTempFileName()
Set-Content -Path $dsJsonPath -Value $dsPayload -Encoding ASCII -NoNewline
Write-Host "Creating data source..." -ForegroundColor Green
Run-Aws "bedrock-agent create-data-source --cli-input-json file://$dsJsonPath" | Out-Null
Write-Host "Created data source for $kbId" -ForegroundColor Green
Remove-Item $dsJsonPath -Force

########################################
# 6) PUBLISH KB ARN TO SSM
########################################

$paramPath = "/connect/$Project/$Environment/bedrock/kb/$slug/arn"
Run-Aws "ssm put-parameter --name `"$paramPath`" --type String --overwrite --value `"$kbArn`"" | Out-Null
Write-Host "Published KB ARN to SSM: $paramPath" -ForegroundColor Green

Write-Host "`n========================================" -ForegroundColor Green
Write-Host "DONE! Summary:" -ForegroundColor Green
Write-Host "  Documents bucket: $bucketName" -ForegroundColor White
Write-Host "  Vector bucket:    $vectorBucketName" -ForegroundColor White
Write-Host "  Vector index:     $IndexName" -ForegroundColor White
Write-Host "  Role:             $roleName" -ForegroundColor White
Write-Host "  KB ID:            $kbId" -ForegroundColor White
Write-Host "  KB ARN:           $kbArn" -ForegroundColor White
Write-Host "  KB ARN SSM:       $paramPath" -ForegroundColor White
Write-Host "========================================" -ForegroundColor Green
