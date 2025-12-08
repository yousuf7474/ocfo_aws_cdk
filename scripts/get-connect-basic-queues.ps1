<#
.SYNOPSIS
    Fetches Connect instance details and Basic Queue ARNs, then stores them in SSM Parameter Store.

.DESCRIPTION
    This script connects to AWS using the specified profile and region, finds the
    4 OCFO Connect instances (OCIO, OFOS, OFT, OTR), retrieves the instance ID, ARN,
    and Basic Queue ARN from each, and stores them in SSM Parameter Store for CDK to use.

.PARAMETER Region
    The AWS region to query (e.g., us-east-1, us-west-2)

.PARAMETER AwsProfile
    The AWS CLI profile name to use for authentication

.PARAMETER AccountId
    The AWS Account ID (used for verification/display purposes)

.PARAMETER Environment
    The environment name (e.g., test, dev, prod) - used to match instance aliases

.EXAMPLE
    .\get-connect-basic-queues.ps1 -Region "us-east-1" -AwsProfile "ocfo_test" -AccountId "647132523552" -Environment "test"
#>

param(
    [Parameter(Mandatory = $true)]
    [string]$Region,

    [Parameter(Mandatory = $true)]
    [string]$AwsProfile,

    [Parameter(Mandatory = $true)]
    [string]$AccountId,

    [Parameter(Mandatory = $true)]
    [string]$Environment
)

# Set error action preference
$ErrorActionPreference = "Stop"

# Define the 4 project prefixes we're looking for
$projectPrefixes = @("ocio", "ofos", "oft", "otr")

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "OCFO Connect Instance & Queue SSM Setup" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Configuration:" -ForegroundColor Yellow
Write-Host "  Region:      $Region"
Write-Host "  Profile:     $AwsProfile"
Write-Host "  Account ID:  $AccountId"
Write-Host "  Environment: $Environment"
Write-Host ""
Write-Host "Looking for instances:" -ForegroundColor Yellow
foreach ($prefix in $projectPrefixes) {
    Write-Host "  - $prefix-aws-$Environment" -ForegroundColor Gray
}
Write-Host ""

# Verify AWS CLI is available
try {
    $awsVersion = aws --version 2>&1
    Write-Host "AWS CLI Version: $awsVersion" -ForegroundColor Gray
}
catch {
    Write-Error "AWS CLI is not installed or not in PATH. Please install AWS CLI."
    exit 1
}

# Verify the profile and get caller identity
Write-Host ""
Write-Host "Verifying AWS credentials..." -ForegroundColor Yellow
try {
    $callerIdentity = aws sts get-caller-identity --profile $AwsProfile --region $Region 2>&1 | ConvertFrom-Json
    $actualAccountId = $callerIdentity.Account
    
    if ($actualAccountId -ne $AccountId) {
        Write-Warning "Provided Account ID ($AccountId) does not match the credentials Account ID ($actualAccountId)"
        $continue = Read-Host "Do you want to continue? (y/n)"
        if ($continue -ne "y") {
            exit 0
        }
    }
    Write-Host "Authenticated as: $($callerIdentity.Arn)" -ForegroundColor Green
}
catch {
    Write-Error "Failed to authenticate with AWS. Please check your profile and credentials."
    Write-Error $_.Exception.Message
    exit 1
}

# Helper function to write SSM parameter
function Set-SSMParameter {
    param(
        [string]$Name,
        [string]$Value,
        [string]$Description
    )
    
    try {
        $result = aws ssm put-parameter `
            --name $Name `
            --value $Value `
            --type "String" `
            --overwrite `
            --description "$Description" `
            --profile $AwsProfile `
            --region $Region 2>&1
        
        if ($LASTEXITCODE -ne 0) {
            Write-Warning "    Failed to write SSM parameter $Name : $result"
            return $false
        }
        
        Write-Host "    SSM: $Name = $Value" -ForegroundColor Green
        return $true
    }
    catch {
        Write-Warning "    Failed to write SSM parameter $Name : $($_.Exception.Message)"
        return $false
    }
}

# Get all Connect instances
Write-Host ""
Write-Host "Fetching Amazon Connect instances..." -ForegroundColor Yellow
try {
    $instancesJson = aws connect list-instances --profile $AwsProfile --region $Region 2>&1
    $instances = ($instancesJson | ConvertFrom-Json).InstanceSummaryList
    
    if ($null -eq $instances -or $instances.Count -eq 0) {
        Write-Host "No Amazon Connect instances found in region $Region" -ForegroundColor Yellow
        exit 0
    }
    
    Write-Host "Found $($instances.Count) Connect instance(s) total" -ForegroundColor Green
}
catch {
    Write-Error "Failed to list Connect instances: $($_.Exception.Message)"
    exit 1
}

# Store results
$results = @{}

# Iterate through each instance and get queues for matching instances
Write-Host ""
Write-Host "Searching for OCFO project instances..." -ForegroundColor Yellow
Write-Host "--------------------------------------------"

foreach ($instance in $instances) {
    $instanceId = $instance.Id
    $instanceAlias = $instance.InstanceAlias
    $instanceArn = $instance.Arn
    
    # Check if this instance matches one of our 4 projects
    $matchedPrefix = $null
    $projectName = $null      # Used for SSM paths: {prefix}-aws (without environment suffix)
    $instanceAliasName = $null # The full instance alias: {prefix}-aws-{env}
    foreach ($prefix in $projectPrefixes) {
        $expectedAlias = "$prefix-aws-$Environment"
        if ($instanceAlias -eq $expectedAlias) {
            $matchedPrefix = $prefix.ToUpper()
            $projectName = "$prefix-aws"  # SSM path uses project name WITHOUT environment suffix
            $instanceAliasName = $expectedAlias
            break
        }
    }
    
    if ($null -eq $matchedPrefix) {
        # Skip instances that don't match our pattern
        continue
    }
    
    Write-Host ""
    Write-Host "Found matching instance: $instanceAlias" -ForegroundColor Cyan
    Write-Host "  Instance ID:  $instanceId" -ForegroundColor White
    Write-Host "  Instance ARN: $instanceArn" -ForegroundColor White
    Write-Host "  SSM Project:  $projectName" -ForegroundColor Gray
    
    $results[$matchedPrefix] = @{
        ProjectName = $projectName           # e.g., "otr-aws" - used for SSM paths
        InstanceAliasName = $instanceAliasName # e.g., "otr-aws-test" - full alias
        InstanceId = $instanceId
        InstanceArn = $instanceArn
        BasicQueueArn = $null
    }
    
    try {
        # List all queues for this instance
        $queuesJson = aws connect list-queues --instance-id $instanceId --queue-types "STANDARD" --profile $AwsProfile --region $Region 2>&1
        $queues = ($queuesJson | ConvertFrom-Json).QueueSummaryList
        
        if ($null -eq $queues -or $queues.Count -eq 0) {
            Write-Host "  No STANDARD queues found" -ForegroundColor Yellow
            continue
        }
        
        # Find the Basic Queue (look for exact match first, then partial match)
        $basicQueue = $queues | Where-Object { $_.Name -eq "BasicQueue" } | Select-Object -First 1
        
        if ($null -eq $basicQueue) {
            $basicQueue = $queues | Where-Object { $_.Name -like "*Basic*Queue*" } | Select-Object -First 1
        }
        
        if ($null -eq $basicQueue) {
            # If no "Basic" queue found, list available queues
            Write-Host "  No 'BasicQueue' found. Available STANDARD queues:" -ForegroundColor Yellow
            foreach ($q in $queues) {
                Write-Host "    - $($q.Name): $($q.Arn)" -ForegroundColor Gray
            }
            # Use the first STANDARD queue as fallback
            $basicQueue = $queues | Select-Object -First 1
            if ($null -ne $basicQueue) {
                Write-Host "  Using first available queue: $($basicQueue.Name)" -ForegroundColor Yellow
            }
        }
        
        if ($null -ne $basicQueue) {
            $queueArn = $basicQueue.Arn
            $queueName = $basicQueue.Name
            
            Write-Host "  Basic Queue: $queueName" -ForegroundColor Green
            Write-Host "  Queue ARN:   $queueArn" -ForegroundColor White
            
            $results[$matchedPrefix].BasicQueueArn = $queueArn
        }
    }
    catch {
        Write-Warning "  Failed to fetch queues for instance $instanceAlias : $($_.Exception.Message)"
    }
}

# Display summary and write to SSM
Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Writing to SSM Parameter Store" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

$ssmWriteCount = 0

if ($results.Count -gt 0) {
    foreach ($prefix in $results.Keys | Sort-Object) {
        $data = $results[$prefix]
        $proj = $data.ProjectName  # e.g., "otr-aws"
        $alias = $data.InstanceAliasName  # e.g., "otr-aws-test"
        
        Write-Host "Project: $alias (SSM path: /connect/$proj/$Environment/...)" -ForegroundColor Yellow
        
        # Write Connect Instance ID to SSM
        # Path format: /connect/{project}/{environment}/instance/id
        $idParam = "/connect/$proj/$Environment/instance/id"
        if (Set-SSMParameter -Name $idParam -Value $data.InstanceId -Description "Connect Instance ID for $alias") {
            $ssmWriteCount++
        }
        
        # Write Connect Instance ARN to SSM
        $arnParam = "/connect/$proj/$Environment/instance/arn"
        if (Set-SSMParameter -Name $arnParam -Value $data.InstanceArn -Description "Connect Instance ARN for $alias") {
            $ssmWriteCount++
        }
        
        # Write BasicQueue ARN to SSM (if found)
        if ($null -ne $data.BasicQueueArn) {
            $queueParam = "/connect/$proj/$Environment/queue/BasicQueue/arn"
            if (Set-SSMParameter -Name $queueParam -Value $data.BasicQueueArn -Description "BasicQueue ARN for $alias") {
                $ssmWriteCount++
            }
        }
        
        Write-Host ""
    }
    
    # Check for missing projects
    $missingProjects = $projectPrefixes | Where-Object { -not $results.ContainsKey($_.ToUpper()) }
    if ($missingProjects.Count -gt 0) {
        Write-Host "Missing projects (not found):" -ForegroundColor Yellow
        foreach ($missing in $missingProjects) {
            Write-Host "  - $missing-aws-$Environment" -ForegroundColor Gray
        }
        Write-Host ""
    }
}
else {
    Write-Host "No OCFO project instances found." -ForegroundColor Yellow
    Write-Host ""
    Write-Host "Expected instance aliases:" -ForegroundColor Gray
    foreach ($prefix in $projectPrefixes) {
        Write-Host "  - $prefix-aws-$Environment" -ForegroundColor Gray
    }
}

# Final summary
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Summary" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Instances found: $($results.Count) / $($projectPrefixes.Count)" -ForegroundColor $(if ($results.Count -eq $projectPrefixes.Count) { "Green" } else { "Yellow" })
Write-Host "SSM parameters written: $ssmWriteCount" -ForegroundColor Green
Write-Host ""

# Display all SSM parameter paths for reference
if ($results.Count -gt 0) {
    Write-Host "SSM Parameter Paths (for CDK):" -ForegroundColor Yellow
    foreach ($prefix in $results.Keys | Sort-Object) {
        $proj = $results[$prefix].ProjectName  # e.g., "otr-aws"
        $alias = $results[$prefix].InstanceAliasName  # e.g., "otr-aws-test"
        Write-Host "  $alias :" -ForegroundColor Cyan
        Write-Host "    /connect/$proj/$Environment/instance/id"
        Write-Host "    /connect/$proj/$Environment/instance/arn"
        if ($null -ne $results[$prefix].BasicQueueArn) {
            Write-Host "    /connect/$proj/$Environment/queue/BasicQueue/arn"
        }
    }
}

Write-Host ""
Write-Host "Script completed." -ForegroundColor Cyan

