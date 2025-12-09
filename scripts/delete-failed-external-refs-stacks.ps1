# PowerShell script to delete failed external-refs stacks
# These stacks failed because of missing CDK assets in the bootstrap bucket

param(
    [string]$Profile = "ocfo_test",
    [string]$Region = "us-east-1"
)

$ErrorActionPreference = "Stop"

# List of failed stacks to delete
$failedStacks = @(
    "oft-aws-test-connect-resources-external-refs",
    "ofos-aws-test-connect-resources-external-refs",
    "otr-aws-test-connect-resources-external-refs",
    "ocio-aws-test-connect-resources-external-refs"
)

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Deleting Failed External-Refs Stacks" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

foreach ($stackName in $failedStacks) {
    Write-Host "Checking stack: $stackName" -ForegroundColor Yellow
    
    try {
        # Check if stack exists and get its status
        $stackInfo = aws cloudformation describe-stacks `
            --stack-name $stackName `
            --region $Region `
            --profile $Profile `
            --output json 2>$null | ConvertFrom-Json
        
        if ($stackInfo -and $stackInfo.Stacks) {
            $status = $stackInfo.Stacks[0].StackStatus
            Write-Host "  Current status: $status" -ForegroundColor Gray
            
            if ($status -match "FAILED|ROLLBACK") {
                Write-Host "  Deleting stack..." -ForegroundColor Magenta
                
                aws cloudformation delete-stack `
                    --stack-name $stackName `
                    --region $Region `
                    --profile $Profile
                
                if ($LASTEXITCODE -eq 0) {
                    Write-Host "  Delete initiated for $stackName" -ForegroundColor Green
                } else {
                    Write-Host "  Failed to delete $stackName" -ForegroundColor Red
                }
            } else {
                Write-Host "  Stack not in failed state, skipping..." -ForegroundColor Gray
            }
        }
    }
    catch {
        Write-Host "  Stack $stackName does not exist or error occurred" -ForegroundColor Gray
    }
    
    Write-Host ""
}

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Waiting for stack deletions to complete..." -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan

foreach ($stackName in $failedStacks) {
    Write-Host "Waiting for $stackName deletion..." -ForegroundColor Yellow
    
    try {
        aws cloudformation wait stack-delete-complete `
            --stack-name $stackName `
            --region $Region `
            --profile $Profile 2>$null
        
        Write-Host "  $stackName deleted successfully" -ForegroundColor Green
    }
    catch {
        Write-Host "  $stackName already deleted or doesn't exist" -ForegroundColor Gray
    }
}

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Stack Deletion Complete!" -ForegroundColor Green
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Next steps:" -ForegroundColor Yellow
Write-Host "1. The CDK Pipelines will automatically redeploy the stacks on next pipeline run" -ForegroundColor White
Write-Host "2. Or manually trigger the pipeline in AWS CodePipeline console" -ForegroundColor White
Write-Host "3. Or run: .\scripts\deploy-connect-stacks.ps1" -ForegroundColor White

