<#
.SYNOPSIS
    Cleans up AWS resources that may conflict with CDK deployments

.DESCRIPTION
    This script removes resources that were created in previous deployment attempts
    or that already exist and conflict with new deployments:
    - Lex V2 bots with conflicting names
    - SSM parameters that already exist
    - S3 buckets (artifacts and pipeline buckets)
    - CloudFormation stacks in failed states

.PARAMETER Project
    The project name (e.g., "ocio-aws", "ofos-aws", "oft-aws")

.PARAMETER Environment
    The environment name (e.g., "test", "prod")

.PARAMETER Region
    AWS region (default: us-east-1)

.PARAMETER DryRun
    If specified, only shows what would be deleted without actually deleting

.PARAMETER IncludeS3
    If specified, also deletes S3 buckets (artifacts and pipeline buckets)
    WARNING: This will permanently delete all data in these buckets!

.EXAMPLE
    .\cleanup-conflicting-resources.ps1 -Project "ocio-aws" -Environment "test" -DryRun
    .\cleanup-conflicting-resources.ps1 -Project "ofos-aws" -Environment "test"
    .\cleanup-conflicting-resources.ps1 -Project "oft-aws" -Environment "test" -IncludeS3
#>

param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("ocio-aws", "ofos-aws", "oft-aws", "otr-aws")]
    [string]$Project,

    [Parameter(Mandatory = $true)]
    [ValidateSet("test", "dev", "prod")]
    [string]$Environment,

    [string]$Region = "us-east-1",

    [switch]$DryRun,

    [switch]$IncludeS3
)

$ErrorActionPreference = "Stop"

Write-Host "=== Cleanup Script for $Project / $Environment ===" -ForegroundColor Cyan
if ($DryRun) {
    Write-Host "[DRY RUN MODE - No changes will be made]" -ForegroundColor Yellow
}
if ($IncludeS3) {
    Write-Host "[S3 CLEANUP ENABLED - Buckets will be deleted!]" -ForegroundColor Red
}

# Function to delete Lex V2 bot if it exists
function Remove-LexBot {
    param([string]$BotName)
    
    Write-Host "`nChecking for Lex bot: $BotName" -ForegroundColor White
    
    try {
        $bots = aws lexv2-models list-bots --region $Region --output json 2>$null | ConvertFrom-Json
        $bot = $bots.botSummaries | Where-Object { $_.botName -eq $BotName }
        
        if ($bot) {
            Write-Host "  Found bot: $($bot.botId)" -ForegroundColor Yellow
            
            if (-not $DryRun) {
                # First, delete all aliases
                $aliases = aws lexv2-models list-bot-aliases --bot-id $bot.botId --region $Region --output json 2>$null | ConvertFrom-Json
                foreach ($alias in $aliases.botAliasSummaries) {
                    if ($alias.botAliasName -ne "TestBotAlias") {
                        Write-Host "  Deleting alias: $($alias.botAliasName)" -ForegroundColor Yellow
                        aws lexv2-models delete-bot-alias --bot-id $bot.botId --bot-alias-id $alias.botAliasId --region $Region --skip-resource-in-use-check 2>$null
                    }
                }
                
                # Wait a moment for alias deletion
                Start-Sleep -Seconds 2
                
                # Delete the bot
                Write-Host "  Deleting bot..." -ForegroundColor Yellow
                aws lexv2-models delete-bot --bot-id $bot.botId --region $Region --skip-resource-in-use-check 2>$null
                Write-Host "  Bot deleted successfully" -ForegroundColor Green
            } else {
                Write-Host "  [DRY RUN] Would delete bot: $($bot.botId)" -ForegroundColor Cyan
            }
        } else {
            Write-Host "  Bot not found (OK)" -ForegroundColor Green
        }
    } catch {
        Write-Host "  Error checking/deleting bot: $_" -ForegroundColor Red
    }
}

# Function to delete SSM parameter if it exists
function Remove-SSMParameter {
    param([string]$ParameterName)
    
    Write-Host "`nChecking for SSM parameter: $ParameterName" -ForegroundColor White
    
    try {
        $param = aws ssm get-parameter --name $ParameterName --region $Region --output json 2>$null
        
        if ($param) {
            Write-Host "  Parameter exists" -ForegroundColor Yellow
            
            if (-not $DryRun) {
                aws ssm delete-parameter --name $ParameterName --region $Region 2>$null
                Write-Host "  Parameter deleted successfully" -ForegroundColor Green
            } else {
                Write-Host "  [DRY RUN] Would delete parameter" -ForegroundColor Cyan
            }
        }
    } catch {
        Write-Host "  Parameter not found (OK)" -ForegroundColor Green
    }
}

# Function to delete S3 bucket and all its contents
function Remove-S3Bucket {
    param([string]$BucketName)
    
    Write-Host "`nChecking for S3 bucket: $BucketName" -ForegroundColor White
    
    try {
        # Check if bucket exists
        $bucketExists = aws s3api head-bucket --bucket $BucketName --region $Region 2>&1
        if ($LASTEXITCODE -ne 0) {
            Write-Host "  Bucket not found (OK)" -ForegroundColor Green
            return
        }
        
        Write-Host "  Bucket exists" -ForegroundColor Yellow
        
        if (-not $DryRun) {
            # First, delete all object versions (for versioned buckets)
            Write-Host "  Deleting all object versions..." -ForegroundColor Yellow
            $versions = aws s3api list-object-versions --bucket $BucketName --region $Region --output json 2>$null | ConvertFrom-Json
            
            if ($versions.Versions) {
                foreach ($version in $versions.Versions) {
                    aws s3api delete-object --bucket $BucketName --key $version.Key --version-id $version.VersionId --region $Region 2>$null | Out-Null
                }
            }
            
            if ($versions.DeleteMarkers) {
                foreach ($marker in $versions.DeleteMarkers) {
                    aws s3api delete-object --bucket $BucketName --key $marker.Key --version-id $marker.VersionId --region $Region 2>$null | Out-Null
                }
            }
            
            # Delete any remaining objects (non-versioned)
            Write-Host "  Emptying bucket..." -ForegroundColor Yellow
            aws s3 rm "s3://$BucketName" --recursive --region $Region 2>$null | Out-Null
            
            # Delete the bucket
            Write-Host "  Deleting bucket..." -ForegroundColor Yellow
            aws s3api delete-bucket --bucket $BucketName --region $Region 2>$null
            
            if ($LASTEXITCODE -eq 0) {
                Write-Host "  Bucket deleted successfully" -ForegroundColor Green
            } else {
                Write-Host "  Failed to delete bucket (may have remaining objects)" -ForegroundColor Red
            }
        } else {
            Write-Host "  [DRY RUN] Would delete bucket and all contents" -ForegroundColor Cyan
        }
    } catch {
        Write-Host "  Error checking/deleting bucket: $_" -ForegroundColor Red
    }
}

# Function to find and delete S3 buckets matching a pattern
function Remove-S3BucketsByPattern {
    param([string]$Pattern)
    
    Write-Host "`nSearching for S3 buckets matching: $Pattern" -ForegroundColor White
    
    try {
        $buckets = aws s3api list-buckets --query "Buckets[?contains(Name, ``$Pattern``)].Name" --output json 2>$null | ConvertFrom-Json
        
        if ($buckets -and $buckets.Count -gt 0) {
            foreach ($bucket in $buckets) {
                Remove-S3Bucket -BucketName $bucket
            }
        } else {
            Write-Host "  No matching buckets found" -ForegroundColor Green
        }
    } catch {
        Write-Host "  Error listing buckets: $_" -ForegroundColor Red
    }
}

# Function to delete CloudFormation stack in failed state
function Remove-FailedStack {
    param([string]$StackName)
    
    Write-Host "`nChecking for CloudFormation stack: $StackName" -ForegroundColor White
    
    try {
        $stack = aws cloudformation describe-stacks --stack-name $StackName --region $Region --output json 2>$null | ConvertFrom-Json
        
        if ($stack.Stacks) {
            $status = $stack.Stacks[0].StackStatus
            Write-Host "  Stack exists with status: $status" -ForegroundColor Yellow
            
            # Only delete if in a failed state
            $failedStates = @("CREATE_FAILED", "ROLLBACK_COMPLETE", "ROLLBACK_FAILED", "DELETE_FAILED", "UPDATE_ROLLBACK_COMPLETE")
            
            if ($failedStates -contains $status) {
                if (-not $DryRun) {
                    Write-Host "  Deleting stack (retain resources to avoid cascading failures)..." -ForegroundColor Yellow
                    
                    # Get all resources in the stack
                    $resources = aws cloudformation list-stack-resources --stack-name $StackName --region $Region --output json 2>$null | ConvertFrom-Json
                    $retainResources = $resources.StackResourceSummaries | Where-Object { 
                        $_.ResourceStatus -notmatch "DELETE" 
                    } | ForEach-Object { $_.LogicalResourceId }
                    
                    if ($retainResources.Count -gt 0) {
                        $retainParam = $retainResources -join " "
                        aws cloudformation delete-stack --stack-name $StackName --region $Region --retain-resources $retainResources 2>$null
                    } else {
                        aws cloudformation delete-stack --stack-name $StackName --region $Region 2>$null
                    }
                    
                    Write-Host "  Stack deletion initiated" -ForegroundColor Green
                } else {
                    Write-Host "  [DRY RUN] Would delete stack" -ForegroundColor Cyan
                }
            } else {
                Write-Host "  Stack is in $status state - skipping (only delete failed stacks)" -ForegroundColor Gray
            }
        }
    } catch {
        Write-Host "  Stack not found (OK)" -ForegroundColor Green
    }
}

# Build stack prefix - format: {project}-{environment}
# Project is already without environment suffix (e.g., "oft-aws" not "oft-aws-test")
$StackPrefix = "$Project-$Environment"

# Also handle old stacks with duplicate environment suffix (bug that was fixed)
$OldStackPrefix = "$Project-$Environment-$Environment"

# Known Lex bot names that may conflict
$LexBots = @(
    "CallbackBot-$Project-$Environment",
    "CallbackBotBot",
    "SurveyBot-$Project-$Environment",
    "MainMenuBot-$Project-$Environment",
    "FAQBot-$Project-$Environment"
)

# Domain-specific Lex bots based on project
switch ($Project) {
    "ocio-aws" {
        $LexBots += @(
            "OCIO-SD-Callback-Bot-$Project-$Environment",
            "OCIO-SD-MainMenu-Bot-$Project-$Environment",
            "OCIO-SD-FAQ-Bot-$Project-$Environment",
            "OCIO-SD-TicketDetails-Bot-$Project-$Environment"
        )
    }
    "ofos-aws" {
        $LexBots += @(
            "OFOS-DIFS-Callback-Bot-$Project-$Environment",
            "OFOS-DIFS-MainMenu-Bot-$Project-$Environment",
            "OFOS-DIFS-FAQ-Bot-$Project-$Environment"
        )
    }
    "oft-aws" {
        $LexBots += @(
            "OFT-CCU-Callback-Bot-$Project-$Environment",
            "OFT-CCU-MainMenu-Bot-$Project-$Environment",
            "OFT-CCU-FAQ-Bot-$Project-$Environment",
            "OFT-UProperty-Callback-Bot-$Project-$Environment",
            "OFT-UProperty-MainMenu-Bot-$Project-$Environment"
        )
    }
}

# SSM parameters that may conflict
$SSMParams = @(
    "/connect/$Project/$Environment/artifacts/bucket",
    "/connect/$Project/$Environment/instance/id",
    "/connect/$Project/$Environment/instance/arn"
)

# CloudFormation stacks that may need cleanup
# Current pattern: {project}-{env}-connect-resources-{suffix}
# Old (buggy) pattern: {project}-{env}-{env}-connect-resources-{suffix}
$Stacks = @(
    # Current naming pattern
    "$StackPrefix-connect-resources-external-refs",
    "$StackPrefix-connect-resources-flows",
    "$StackPrefix-connect-resources-hours",
    "$StackPrefix-connect-resources-queues",
    "$StackPrefix-connect-resources-modules",
    "$StackPrefix-connect-resources-lambda",
    "$StackPrefix-connect-resources-ddb",
    "$StackPrefix-connect-resources-inqueue",
    "$StackPrefix-deploy-$StackPrefix-instance-params",
    "$StackPrefix-connect-resources-pipeline",
    # Old naming pattern (with duplicate environment suffix)
    "$OldStackPrefix-connect-resources-external-refs",
    "$OldStackPrefix-connect-resources-flows",
    "$OldStackPrefix-connect-resources-hours",
    "$OldStackPrefix-connect-resources-queues",
    "$OldStackPrefix-connect-resources-modules",
    "$OldStackPrefix-connect-resources-lambda",
    "$OldStackPrefix-connect-resources-ddb",
    "$OldStackPrefix-connect-resources-inqueue",
    "$OldStackPrefix-deploy-$OldStackPrefix-instance-params",
    "$OldStackPrefix-connect-resources-pipeline"
)

# S3 bucket patterns to clean up
# Pattern 1: {project}-{env}-artifacts-{account}-{region}
# Pattern 2: {project}-{env}-pipeline-pipelineartifactsbucket*
# Pattern 3: {project}-{env}-{env}-connec-pipelineartifactsbucket* (old buggy pattern)
$S3BucketPatterns = @(
    "$StackPrefix-artifacts",
    "$StackPrefix-pipeline-pipelineartifacts",
    "$StackPrefix-connec",
    "$StackPrefix-connect",
    # Old patterns with duplicate environment
    "$OldStackPrefix-connec",
    "$OldStackPrefix-connect"
)

Write-Host "`n=== Cleaning up Lex Bots ===" -ForegroundColor Cyan
foreach ($bot in $LexBots) {
    Remove-LexBot -BotName $bot
}

Write-Host "`n=== Cleaning up SSM Parameters ===" -ForegroundColor Cyan
foreach ($param in $SSMParams) {
    Remove-SSMParameter -ParameterName $param
}

if ($IncludeS3) {
    Write-Host "`n=== Cleaning up S3 Buckets ===" -ForegroundColor Cyan
    Write-Host "WARNING: This will permanently delete all data in matching buckets!" -ForegroundColor Red
    foreach ($pattern in $S3BucketPatterns) {
        Remove-S3BucketsByPattern -Pattern $pattern
    }
} else {
    Write-Host "`n=== S3 Bucket Cleanup Skipped ===" -ForegroundColor Gray
    Write-Host "Use -IncludeS3 flag to also delete S3 buckets" -ForegroundColor Gray
}

Write-Host "`n=== Checking CloudFormation Stacks ===" -ForegroundColor Cyan
foreach ($stack in $Stacks) {
    Remove-FailedStack -StackName $stack
}

Write-Host "`n=== Cleanup Complete ===" -ForegroundColor Cyan
if ($DryRun) {
    Write-Host "This was a dry run. Re-run without -DryRun to actually delete resources." -ForegroundColor Yellow
}
