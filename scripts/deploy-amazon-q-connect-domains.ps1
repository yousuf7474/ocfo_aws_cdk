<#
.SYNOPSIS
    Creates Amazon Q in Connect domains for all 4 Connect instances with S3 integrations.

.DESCRIPTION
    This script:
    - Creates Amazon Q in Connect domains for otr, ofos, oft, and ocio instances
    - Retrieves Bedrock KB S3 bucket locations from SSM Parameter Store
    - Configures domain encryption using the appropriate S3 KMS keys
    - Creates S3 data integrations via App Integrations
    - Associates the Bedrock KB S3 buckets with each domain as data sources

.PARAMETER Profile
    AWS CLI profile to use. Defaults to 'ocfo_test'.

.PARAMETER Region
    AWS region. Defaults to 'us-east-1'.

.PARAMETER Environment
    Environment name. Defaults to 'test'.

.EXAMPLE
    .\deploy-amazon-q-connect-domains.ps1
    .\deploy-amazon-q-connect-domains.ps1 -Profile "my-profile" -Region "us-east-1"

.NOTES
    Requires AWS CLI v2.13+ for qconnect and appintegrations commands.
    Domain mappings:
      otr-aws-test  -> otr-domain
      ofos-aws-test -> ofos-domain
      oft-aws-test  -> oft-domain
      ocio-aws-test -> ocio-domain
#>

param(
    [string] $Profile = "ocfo_test",
    [string] $Region = "us-east-1",
    [string] $Environment = "test",
    [string] $AssumeRoleArn = ""  # Role ARN to assume for KMS access
)

# Don't stop on AWS CLI stderr output - we check $LASTEXITCODE manually
$ErrorActionPreference = "Continue"

# Variables to store assumed role credentials
$script:AssumedRoleCredentials = $null

# Function to assume IAM role and get temporary credentials
function Initialize-AssumedRole {
    param([string]$RoleArn)
    
    Write-Log "Assuming role: $RoleArn" "Cyan"
    
    $sessionName = "AmazonQConnectDeployment-$(Get-Date -Format 'yyyyMMddHHmmss')"
    
    $pinfo = New-Object System.Diagnostics.ProcessStartInfo
    $pinfo.FileName = "aws"
    $pinfo.Arguments = "sts assume-role --role-arn `"$RoleArn`" --role-session-name `"$sessionName`" --profile $Profile --output json"
    $pinfo.RedirectStandardOutput = $true
    $pinfo.RedirectStandardError = $true
    $pinfo.UseShellExecute = $false
    $pinfo.CreateNoWindow = $true
    
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $pinfo
    $process.Start() | Out-Null
    
    $stdout = $process.StandardOutput.ReadToEnd()
    $stderr = $process.StandardError.ReadToEnd()
    $process.WaitForExit()
    
    if ($process.ExitCode -ne 0) {
        Write-Log "ERROR: Failed to assume role: $stderr" "Red"
        return $false
    }
    
    try {
        $response = $stdout | ConvertFrom-Json
        $script:AssumedRoleCredentials = @{
            AccessKeyId     = $response.Credentials.AccessKeyId
            SecretAccessKey = $response.Credentials.SecretAccessKey
            SessionToken    = $response.Credentials.SessionToken
            Expiration      = $response.Credentials.Expiration
        }
        Write-Log "Successfully assumed role. Session expires: $($response.Credentials.Expiration)" "Green"
        return $true
    }
    catch {
        Write-Log "ERROR: Failed to parse assume-role response: $_" "Red"
        return $false
    }
}

# Helper function to run AWS CLI and capture output properly
function Invoke-AwsCli {
    param([string]$Command, [switch]$ShowCommand, [switch]$UseAssumedRole)
    
    if ($ShowCommand) {
        Write-Log "Running: aws $Command" "Gray"
    }
    
    $pinfo = New-Object System.Diagnostics.ProcessStartInfo
    $pinfo.FileName = "aws"
    $pinfo.Arguments = $Command
    $pinfo.RedirectStandardOutput = $true
    $pinfo.RedirectStandardError = $true
    $pinfo.UseShellExecute = $false
    $pinfo.CreateNoWindow = $true
    
    # If we have assumed role credentials and UseAssumedRole is specified, set environment variables
    if ($UseAssumedRole -and $script:AssumedRoleCredentials) {
        $pinfo.EnvironmentVariables["AWS_ACCESS_KEY_ID"] = $script:AssumedRoleCredentials.AccessKeyId
        $pinfo.EnvironmentVariables["AWS_SECRET_ACCESS_KEY"] = $script:AssumedRoleCredentials.SecretAccessKey
        $pinfo.EnvironmentVariables["AWS_SESSION_TOKEN"] = $script:AssumedRoleCredentials.SessionToken
    }
    
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $pinfo
    $process.Start() | Out-Null
    
    $stdout = $process.StandardOutput.ReadToEnd()
    $stderr = $process.StandardError.ReadToEnd()
    $process.WaitForExit()
    
    $script:LastCliExitCode = $process.ExitCode
    $script:LastCliError = $stderr
    
    if ($process.ExitCode -ne 0 -and $stderr) {
        return $stderr.Trim()
    }
    return $stdout.Trim()
}

# Variable to track CLI namespace (qconnect vs wisdom)
$script:WisdomNamespace = "qconnect"

# Helper function to write file without BOM (required for AWS CLI)
function Write-FileNoBom {
    param(
        [string]$Path,
        [string]$Content
    )
    $utf8NoBom = New-Object System.Text.UTF8Encoding $false
    [System.IO.File]::WriteAllText($Path, $Content, $utf8NoBom)
}

# Domain configuration mapping
# Amazon Q domains use OtherServices KMS key (for Connect service), S3 integrations use S3 KMS key
$DomainConfig = @{
    "otr"  = @{
        Project              = "otr-aws"
        DomainName           = "otr-domain"
        OtherServicesKmsArn  = "arn:aws:kms:us-east-1:061051261798:key/0465b6a9-86ca-4720-958f-b0940c825521"
        S3KmsKeyArn          = "arn:aws:kms:us-east-1:061051261798:key/de49148d-bd92-4340-9ddd-864f40c9eb29"
    }
    "ofos" = @{
        Project              = "ofos-aws"
        DomainName           = "ofos-domain"
        OtherServicesKmsArn  = "arn:aws:kms:us-east-1:061051261798:key/9e6ce2d8-0460-407d-b076-cf9f40cba74a"
        S3KmsKeyArn          = "arn:aws:kms:us-east-1:061051261798:key/adeec607-34a4-466e-a799-5b915b8b8345"
    }
    "oft"  = @{
        Project              = "oft-aws"
        DomainName           = "oft-domain"
        OtherServicesKmsArn  = "arn:aws:kms:us-east-1:061051261798:key/6a187304-bad7-4d9a-9b24-75e6f9d5618f"
        S3KmsKeyArn          = "arn:aws:kms:us-east-1:061051261798:key/8d06f4d3-fc10-45df-9e64-961059f44eae"
    }
    "ocio" = @{
        Project              = "ocio-aws"
        DomainName           = "ocio-domain"
        OtherServicesKmsArn  = "arn:aws:kms:us-east-1:061051261798:key/f2a5f8d3-9cdd-4db2-8ec5-b693b419d854"
        S3KmsKeyArn          = "arn:aws:kms:us-east-1:061051261798:key/cdf2375d-caea-4571-af1c-623ce31c62c1"
    }
}

# Global account ID (set during initialization)
$script:AccountId = $null

function Write-Log {
    param([string]$Message, [string]$Color = "White")
    Write-Host "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $Message" -ForegroundColor $Color
}

function Get-SsmParameter {
    param([string]$ParamName)
    
    $result = Invoke-AwsCli "ssm get-parameter --name `"$ParamName`" --with-decryption --query `"Parameter.Value`" --output text --region $Region --profile $Profile"
    
    if ($script:LastCliExitCode -ne 0 -or [string]::IsNullOrWhiteSpace($result) -or $result -like "*ParameterNotFound*" -or $result -like "*error*") {
        Write-Log "SSM parameter not found: $ParamName" "Yellow"
        return $null
    }
    return $result.Trim()
}

function Get-ConnectInstanceId {
    param([string]$Project)
    
    $paramPath = "/connect/$Project/$Environment/instance/id"
    return Get-SsmParameter -ParamName $paramPath
}

function Get-BedrockKbS3Bucket {
    param([string]$Project)
    
    $paramPath = "/connect/$Project/$Environment/bedrock/kb/bucket"
    return Get-SsmParameter -ParamName $paramPath
}

function Get-ExistingQConnectDomain {
    param([string]$DomainName)
    
    Write-Log "Checking if Amazon Q domain '$DomainName' already exists..." "Cyan"
    
    $domainsJson = Invoke-AwsCli "$($script:WisdomNamespace) list-assistants --region $Region --output json" -UseAssumedRole
    
    if ($script:LastCliExitCode -ne 0 -or [string]::IsNullOrWhiteSpace($domainsJson)) {
        if ($script:LastCliError) {
            Write-Log "CLI Error: $($script:LastCliError)" "Yellow"
        }
        return $null
    }
    
    try {
        $domains = $domainsJson | ConvertFrom-Json
        $existing = $domains.assistantSummaries | Where-Object { $_.name -eq $DomainName }
        if ($existing) {
            Write-Log "Found existing domain: $($existing.assistantId)" "Yellow"
            return $existing
        }
    }
    catch {
        Write-Log "Error parsing domains response: $_" "Yellow"
    }
    return $null
}

function Get-ExistingDataIntegration {
    param([string]$IntegrationName)
    
    $integrationsJson = Invoke-AwsCli "appintegrations list-data-integrations --region $Region --output json" -UseAssumedRole
    
    if ($script:LastCliExitCode -ne 0 -or [string]::IsNullOrWhiteSpace($integrationsJson)) {
        return $null
    }
    
    try {
        $integrations = $integrationsJson | ConvertFrom-Json
        $existing = $integrations.DataIntegrations | Where-Object { $_.Name -eq $IntegrationName }
        if ($existing) {
            Write-Log "Found existing data integration: $($existing.DataIntegrationArn)" "Yellow"
            return $existing
        }
    }
    catch {
        Write-Log "Error parsing data integrations: $_" "Yellow"
    }
    return $null
}

function New-QConnectDomain {
    param(
        [string]$DomainName,
        [string]$KmsKeyArn
    )
    
    Write-Log "Creating Amazon Q in Connect domain: $DomainName" "Green"
    
    # Check if domain already exists
    $existingDomain = Get-ExistingQConnectDomain -DomainName $DomainName
    if ($existingDomain) {
        Write-Log "Domain '$DomainName' already exists. Skipping creation." "Yellow"
        return $existingDomain
    }
    
    # Create the assistant (domain) with encryption - pass as inline JSON
    $serverSideEncConfig = "kmsKeyId=$KmsKeyArn"
    
    Write-Log "Using CLI namespace: $($script:WisdomNamespace)" "Gray"
    Write-Log "Using assumed role for KMS access" "Gray"
    
    # Use shorthand syntax for the encryption config - use assumed role for KMS access
    $resultJson = Invoke-AwsCli "$($script:WisdomNamespace) create-assistant --name `"$DomainName`" --type AGENT --server-side-encryption-configuration $serverSideEncConfig --region $Region --output json" -ShowCommand -UseAssumedRole
    
    if ($script:LastCliExitCode -ne 0) {
        Write-Log "Error creating domain: $resultJson" "Red"
        if ($script:LastCliError) {
            Write-Log "CLI Error Details: $($script:LastCliError)" "Red"
        }
        return $null
    }
    
    try {
        $assistant = $resultJson | ConvertFrom-Json
    }
    catch {
        Write-Log "Failed to parse response: $resultJson" "Red"
        return $null
    }
    
    Write-Log "Created Amazon Q domain: $($assistant.assistant.assistantId)" "Green"
    
    # Wait for assistant to become ACTIVE
    Write-Log "Waiting for domain to become ACTIVE..." "Cyan"
    $maxWait = 180
    $waited = 0
    $status = "CREATE_IN_PROGRESS"
    
    while ($status -ne "ACTIVE" -and $waited -lt $maxWait) {
        Start-Sleep -Seconds 10
        $waited += 10
        
        $statusCheckJson = Invoke-AwsCli "$($script:WisdomNamespace) get-assistant --assistant-id $($assistant.assistant.assistantId) --region $Region --output json" -UseAssumedRole
        
        if ($script:LastCliExitCode -eq 0 -and -not [string]::IsNullOrWhiteSpace($statusCheckJson)) {
            try {
                $statusCheck = $statusCheckJson | ConvertFrom-Json
                $status = $statusCheck.assistant.status
            }
            catch {
                # Ignore parse errors during status check
            }
        }
        Write-Log "  Status: $status (waited ${waited}s)" "Cyan"
    }
    
    if ($status -ne "ACTIVE") {
        Write-Log "Warning: Domain did not become ACTIVE within timeout" "Yellow"
    }
    
    return $assistant.assistant
}

function New-S3DataIntegration {
    param(
        [string]$IntegrationName,
        [string]$S3BucketName,
        [string]$KmsKeyArn
    )
    
    Write-Log "Creating S3 Data Integration: $IntegrationName" "Green"
    
    # Check if integration already exists
    $existingIntegration = Get-ExistingDataIntegration -IntegrationName $IntegrationName
    if ($existingIntegration) {
        Write-Log "Data integration '$IntegrationName' already exists." "Yellow"
        return $existingIntegration
    }
    
    # Create source URI for S3
    $sourceUri = "s3://$S3BucketName"
    
    # S3 unstructured data does not support FileConfiguration or ObjectConfiguration
    # Just use source-uri and kms-key
    $resultJson = Invoke-AwsCli "appintegrations create-data-integration --name `"$IntegrationName`" --source-uri `"$sourceUri`" --kms-key `"$KmsKeyArn`" --region $Region --output json" -UseAssumedRole
        
        if ($script:LastCliExitCode -ne 0) {
            Write-Log "Error creating data integration: $resultJson" "Red"
            if ($script:LastCliError) {
                Write-Log "Details: $($script:LastCliError)" "Red"
            }
            return $null
        }
        
    try {
        $integration = $resultJson | ConvertFrom-Json
        Write-Log "Created data integration: $($integration.Arn)" "Green"
        return $integration
    }
    catch {
        Write-Log "Failed to parse response: $resultJson" "Red"
        return $null
    }
}

function New-QConnectKnowledgeBaseWithS3 {
    param(
        [string]$AssistantId,
        [string]$KnowledgeBaseName,
        [string]$DataIntegrationArn,
        [string]$KmsKeyArn
    )
    
    Write-Log "Creating Amazon Q knowledge base with S3 integration: $KnowledgeBaseName" "Green"
    
    # Check if knowledge base already exists
    $kbListJson = Invoke-AwsCli "$($script:WisdomNamespace) list-knowledge-bases --region $Region --output json" -UseAssumedRole
    
    if ($script:LastCliExitCode -eq 0 -and -not [string]::IsNullOrWhiteSpace($kbListJson)) {
        try {
            $kbList = $kbListJson | ConvertFrom-Json
            $existingKb = $kbList.knowledgeBaseSummaries | Where-Object { $_.name -eq $KnowledgeBaseName }
            if ($existingKb) {
                Write-Log "Knowledge base '$KnowledgeBaseName' already exists: $($existingKb.knowledgeBaseId)" "Yellow"
                return $existingKb
            }
        }
        catch {
            Write-Log "Error parsing knowledge bases: $_" "Yellow"
        }
    }
    
    # Use shorthand syntax for configurations to avoid file encoding issues
    $sourceConfigStr = "appIntegrations={appIntegrationArn=$DataIntegrationArn}"
    $encConfigStr = "kmsKeyId=$KmsKeyArn"
    
    # Use assumed role for KMS access
    $resultJson = Invoke-AwsCli "$($script:WisdomNamespace) create-knowledge-base --name `"$KnowledgeBaseName`" --knowledge-base-type EXTERNAL --source-configuration $sourceConfigStr --server-side-encryption-configuration $encConfigStr --region $Region --output json" -UseAssumedRole
    
    if ($script:LastCliExitCode -ne 0) {
        Write-Log "Error creating knowledge base: $resultJson" "Red"
        return $null
    }
    
    try {
        $kb = $resultJson | ConvertFrom-Json
        Write-Log "Created knowledge base: $($kb.knowledgeBase.knowledgeBaseId)" "Green"
    }
    catch {
        Write-Log "Failed to parse response: $resultJson" "Red"
        return $null
    }
    
    # Wait for knowledge base to become ready
    Write-Log "Waiting for knowledge base to be ready..." "Cyan"
    Start-Sleep -Seconds 10
    
    return $kb.knowledgeBase
}

function Add-AssistantAssociation {
    param(
        [string]$AssistantId,
        [string]$KnowledgeBaseId
    )
    
    Write-Log "Associating knowledge base with assistant..." "Cyan"
    
    # Check if already associated
    $assocListJson = Invoke-AwsCli "$($script:WisdomNamespace) list-assistant-associations --assistant-id $AssistantId --region $Region --output json" -UseAssumedRole
    
    if ($script:LastCliExitCode -eq 0 -and -not [string]::IsNullOrWhiteSpace($assocListJson)) {
        try {
            $assocList = $assocListJson | ConvertFrom-Json
            $existingAssoc = $assocList.assistantAssociationSummaries | Where-Object { 
                $_.associationData.knowledgeBaseId -eq $KnowledgeBaseId 
            }
            if ($existingAssoc) {
                Write-Log "Association already exists." "Yellow"
                return $true
            }
        }
        catch {
            Write-Log "Error parsing associations: $_" "Yellow"
        }
    }
    
    # Use shorthand syntax to avoid file encoding issues
    $associationStr = "knowledgeBaseId=$KnowledgeBaseId"
    
    $resultJson = Invoke-AwsCli "$($script:WisdomNamespace) create-assistant-association --assistant-id $AssistantId --association-type KNOWLEDGE_BASE --association $associationStr --region $Region --output json" -UseAssumedRole
    
    if ($script:LastCliExitCode -ne 0) {
        if ($resultJson -like "*already exists*" -or $resultJson -like "*AlreadyExists*" -or $resultJson -like "*ConflictException*") {
            Write-Log "Association already exists." "Yellow"
            return $true
        }
        Write-Log "Error creating association: $resultJson" "Red"
        return $false
    }
    
    Write-Log "Successfully associated knowledge base with assistant." "Green"
    return $true
}

function Invoke-IntegrationWithConnectInstance {
    param(
        [string]$AssistantId,
        [string]$ConnectInstanceId
    )
    
    Write-Log "Integrating Amazon Q domain with Connect instance..." "Cyan"
    
    # Check if already integrated
    $integListJson = Invoke-AwsCli "connect list-integration-associations --instance-id $ConnectInstanceId --integration-type WISDOM_ASSISTANT --region $Region --output json" -UseAssumedRole
    
    if ($script:LastCliExitCode -eq 0 -and -not [string]::IsNullOrWhiteSpace($integListJson)) {
        try {
            $integList = $integListJson | ConvertFrom-Json
            $existingInteg = $integList.IntegrationAssociationSummaryList | Where-Object { 
                $_.IntegrationArn -like "*$AssistantId*" 
            }
            if ($existingInteg) {
                Write-Log "Integration already exists with Connect instance." "Yellow"
                return $true
            }
        }
        catch {
            Write-Log "Error parsing integrations: $_" "Yellow"
        }
    }
    
    # Create integration association
    $assistantArn = "arn:aws:wisdom:${Region}:${script:AccountId}:assistant/$AssistantId"
    
    $resultJson = Invoke-AwsCli "connect create-integration-association --instance-id $ConnectInstanceId --integration-type WISDOM_ASSISTANT --integration-arn `"$assistantArn`" --region $Region --output json" -UseAssumedRole
    
    if ($script:LastCliExitCode -ne 0) {
        if ($resultJson -like "*already exists*" -or $resultJson -like "*DuplicateResource*") {
            Write-Log "Integration already exists with Connect instance." "Yellow"
            return $true
        }
        Write-Log "Error creating Connect integration: $resultJson" "Red"
        return $false
    }
    
    Write-Log "Successfully integrated with Connect instance." "Green"
    return $true
}

function Invoke-KnowledgeBaseIntegrationWithConnect {
    param(
        [string]$KnowledgeBaseId,
        [string]$ConnectInstanceId
    )
    
    Write-Log "Integrating Knowledge Base with Connect instance..." "Cyan"
    
    $kbArn = "arn:aws:wisdom:${Region}:${script:AccountId}:knowledge-base/$KnowledgeBaseId"
    
    $resultJson = Invoke-AwsCli "connect create-integration-association --instance-id $ConnectInstanceId --integration-type WISDOM_KNOWLEDGE_BASE --integration-arn `"$kbArn`" --region $Region --output json" -UseAssumedRole
    
    if ($script:LastCliExitCode -ne 0) {
        if ($resultJson -like "*already exists*" -or $resultJson -like "*DuplicateResource*") {
            Write-Log "Knowledge base integration already exists." "Yellow"
            return $true
        }
        Write-Log "Error creating KB Connect integration: $resultJson" "Yellow"
        return $false
    }
    
    Write-Log "Successfully integrated knowledge base with Connect." "Green"
    return $true
}

# ============================================================================
# MAIN EXECUTION
# ============================================================================

Write-Log "================================================================" "Cyan"
Write-Log "   Amazon Q in Connect Domain Deployment with S3 Integration" "Cyan"
Write-Log "================================================================" "Cyan"
Write-Log "Profile: $Profile" "White"
Write-Log "Region: $Region" "White"
Write-Log "Environment: $Environment" "White"
Write-Log "================================================================" "Cyan"

# Verify AWS CLI v2 is installed
$awsVersion = Invoke-AwsCli "--version"
Write-Log "AWS CLI Version: $awsVersion" "Cyan"

if ($awsVersion -notlike "*aws-cli/2*") {
    Write-Log "ERROR: This script requires AWS CLI v2. Please upgrade." "Red"
    exit 1
}

# Get AWS Account ID
$script:AccountId = Invoke-AwsCli "sts get-caller-identity --profile $Profile --output text --query Account"
if ($script:LastCliExitCode -ne 0 -or [string]::IsNullOrWhiteSpace($script:AccountId)) {
    Write-Log "ERROR: Failed to get AWS Account ID. Check your credentials." "Red"
    exit 1
}
Write-Log "AWS Account ID: $script:AccountId" "White"

# Assume role if specified (required for cross-account KMS access)
if ([string]::IsNullOrWhiteSpace($AssumeRoleArn)) {
    # Default to the CDK CloudFormation execution role for KMS access
    $AssumeRoleArn = "arn:aws:iam::${script:AccountId}:role/cdk-hnb659fds-cfn-exec-role-${script:AccountId}-${Region}"
    Write-Log "Using default CDK execution role for KMS access" "Cyan"
}

$roleAssumed = Initialize-AssumedRole -RoleArn $AssumeRoleArn
if (-not $roleAssumed) {
    Write-Log "WARNING: Could not assume role. Proceeding without assumed role credentials." "Yellow"
    Write-Log "         KMS operations with cross-account keys may fail." "Yellow"
}

# Test which CLI namespace is available (qconnect vs wisdom)
Write-Log "Detecting Amazon Q in Connect CLI namespace..." "Cyan"
$testResult = Invoke-AwsCli "qconnect help"
if ($script:LastCliExitCode -ne 0 -or $testResult -like "*Unknown command*" -or $testResult -like "*Invalid choice*") {
    Write-Log "qconnect namespace not available, using wisdom namespace" "Yellow"
    $script:WisdomNamespace = "wisdom"
} else {
    Write-Log "Using qconnect namespace" "Green"
    $script:WisdomNamespace = "qconnect"
}

# Process each Connect instance
$results = @()

foreach ($instance in $DomainConfig.Keys) {
    Write-Log "" "White"
    Write-Log "================================================================" "Magenta"
    Write-Log "   Processing: $($instance.ToUpper())" "Magenta"
    Write-Log "================================================================" "Magenta"
    
    $config = $DomainConfig[$instance]
    $project = $config.Project
    $domainName = $config.DomainName
    $domainKmsKeyArn = $config.OtherServicesKmsArn  # For Amazon Q domain (Connect service)
    $s3KmsKeyArn = $config.S3KmsKeyArn              # For S3 data integration
    
    Write-Log "Project: $project" "White"
    Write-Log "Domain Name: $domainName" "White"
    Write-Log "Domain KMS Key ARN (OtherServices): $domainKmsKeyArn" "White"
    Write-Log "S3 KMS Key ARN: $s3KmsKeyArn" "White"
    
    # Get Connect Instance ID from SSM
    $connectInstanceId = Get-ConnectInstanceId -Project $project
    if (-not $connectInstanceId) {
        Write-Log "ERROR: Could not retrieve Connect Instance ID for $project from SSM" "Red"
        $results += @{
            Instance  = $instance
            Status    = "FAILED"
            Reason    = "Connect Instance ID not found in SSM"
        }
        continue
    }
    Write-Log "Connect Instance ID: $connectInstanceId" "White"
    
    # Get Bedrock KB S3 Bucket from SSM
    $s3Bucket = Get-BedrockKbS3Bucket -Project $project
    if (-not $s3Bucket) {
        Write-Log "WARNING: Could not retrieve Bedrock KB S3 bucket for $project from SSM" "Yellow"
        Write-Log "Will create domain without S3 integration" "Yellow"
    }
    else {
        Write-Log "Bedrock KB S3 Bucket: $s3Bucket" "White"
    }
    
    # Step 1: Create Amazon Q Domain (Assistant) - uses OtherServices KMS key
    Write-Log "" "White"
    Write-Log "--- Step 1: Create Amazon Q Domain ---" "Yellow"
    $assistant = New-QConnectDomain `
        -DomainName $domainName `
        -KmsKeyArn $domainKmsKeyArn
    
    if (-not $assistant) {
        Write-Log "ERROR: Failed to create Amazon Q domain for $instance" "Red"
        $results += @{
            Instance     = $instance
            Status       = "FAILED"
            Reason       = "Domain creation failed"
        }
        continue
    }
    
    $assistantId = if ($assistant.assistantId) { $assistant.assistantId } else { $assistant.assistantId }
    Write-Log "Assistant ID: $assistantId" "Green"
    
    # Step 2: Integrate Domain with Connect Instance
    Write-Log "" "White"
    Write-Log "--- Step 2: Integrate Domain with Connect Instance ---" "Yellow"
    $integrationSuccess = Invoke-IntegrationWithConnectInstance `
        -AssistantId $assistantId `
        -ConnectInstanceId $connectInstanceId
    
    $kbId = $null
    $dataIntegrationArn = $null
    
    # Step 3: Create S3 Data Integration (if bucket exists)
    if ($s3Bucket) {
        Write-Log "" "White"
        Write-Log "--- Step 3: Create S3 Data Integration ---" "Yellow"
        
        $integrationName = "$domainName-s3-integration"
        $dataIntegration = New-S3DataIntegration `
            -IntegrationName $integrationName `
            -S3BucketName $s3Bucket `
            -KmsKeyArn $s3KmsKeyArn
        
        if ($dataIntegration) {
            $dataIntegrationArn = if ($dataIntegration.Arn) { $dataIntegration.Arn } else { $dataIntegration.DataIntegrationArn }
            Write-Log "Data Integration ARN: $dataIntegrationArn" "Green"
            
            # Step 4: Create Knowledge Base with S3 Integration
            Write-Log "" "White"
            Write-Log "--- Step 4: Create Knowledge Base with S3 ---" "Yellow"
            
            $kbName = "$domainName-kb"
            $kb = New-QConnectKnowledgeBaseWithS3 `
                -AssistantId $assistantId `
                -KnowledgeBaseName $kbName `
                -DataIntegrationArn $dataIntegrationArn `
                -KmsKeyArn $s3KmsKeyArn
            
            if ($kb) {
                $kbId = if ($kb.knowledgeBaseId) { $kb.knowledgeBaseId } else { $kb.knowledgeBaseId }
                Write-Log "Knowledge Base ID: $kbId" "Green"
                
                # Step 5: Associate Knowledge Base with Assistant
                Write-Log "" "White"
                Write-Log "--- Step 5: Associate Knowledge Base with Domain ---" "Yellow"
                Add-AssistantAssociation -AssistantId $assistantId -KnowledgeBaseId $kbId
                
                # Step 6: Integrate Knowledge Base with Connect Instance
                Write-Log "" "White"
                Write-Log "--- Step 6: Integrate Knowledge Base with Connect ---" "Yellow"
                Invoke-KnowledgeBaseIntegrationWithConnect `
                    -KnowledgeBaseId $kbId `
                    -ConnectInstanceId $connectInstanceId
            }
            else {
                Write-Log "WARNING: Failed to create knowledge base" "Yellow"
            }
        }
        else {
            Write-Log "WARNING: Failed to create data integration for S3" "Yellow"
        }
    }
    
    $results += @{
        Instance            = $instance
        DomainName          = $domainName
        AssistantId         = $assistantId
        KnowledgeBaseId     = $kbId
        DataIntegrationArn  = $dataIntegrationArn
        Status              = "SUCCESS"
        S3Bucket            = $s3Bucket
        ConnectInstanceId   = $connectInstanceId
    }
    
    Write-Log "" "White"
    Write-Log "Completed setup for $instance" "Green"
}

# Summary
Write-Log "" "White"
Write-Log "================================================================" "Cyan"
Write-Log "                    DEPLOYMENT SUMMARY" "Cyan"
Write-Log "================================================================" "Cyan"

$successCount = 0
$failCount = 0

foreach ($result in $results) {
    Write-Log "" "White"
    if ($result.Status -eq "SUCCESS") {
        $successCount++
        Write-Log "[SUCCESS] $($result.Instance.ToUpper())" "Green"
        Write-Log "  Domain Name:        $($result.DomainName)" "White"
        Write-Log "  Assistant ID:       $($result.AssistantId)" "White"
        Write-Log "  Connect Instance:   $($result.ConnectInstanceId)" "White"
        if ($result.S3Bucket) {
            Write-Log "  S3 Bucket:          $($result.S3Bucket)" "White"
        }
        if ($result.KnowledgeBaseId) {
            Write-Log "  Knowledge Base ID:  $($result.KnowledgeBaseId)" "White"
        }
        if ($result.DataIntegrationArn) {
            Write-Log "  Data Integration:   $($result.DataIntegrationArn)" "White"
        }
    }
    else {
        $failCount++
        Write-Log "[FAILED] $($result.Instance.ToUpper()): $($result.Reason)" "Red"
    }
}

Write-Log "" "White"
Write-Log "================================================================" "Cyan"
Write-Log "Total: $($results.Count) | Success: $successCount | Failed: $failCount" "Cyan"
Write-Log "================================================================" "Cyan"
Write-Log "" "White"

if ($failCount -gt 0) {
    Write-Log "Deployment completed with errors!" "Yellow"
    exit 1
}
else {
    Write-Log "Deployment completed successfully!" "Green"
    exit 0
}
