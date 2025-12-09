# PowerShell script to trigger all CodePipeline pipelines

param(
    [string]$Profile = "ocfo_test",
    [string]$Region = "us-east-1"
)

$ErrorActionPreference = "Stop"

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Triggering CDK Pipelines" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "This will trigger all pipelines to:" -ForegroundColor Gray
Write-Host "  1. Pull latest code from repository" -ForegroundColor Gray
Write-Host "  2. Run cdk synth to generate new templates" -ForegroundColor Gray
Write-Host "  3. Publish assets to S3" -ForegroundColor Gray
Write-Host "  4. Deploy stacks with correct asset references" -ForegroundColor Gray
Write-Host ""

# First, list the actual pipeline names
Write-Host "Finding pipeline names..." -ForegroundColor Yellow
$pipelineListJson = aws codepipeline list-pipelines --region $Region --profile $Profile --output json
$pipelineList = $pipelineListJson | ConvertFrom-Json

$actualPipelines = @()
foreach ($pipeline in $pipelineList.pipelines) {
    # Match pipelines like "otr-aws-test-pipeline", "ofos-aws-test-pipeline", etc.
    # Use the shorter name (without the random suffix) for triggering
    if ($pipeline.name -match "^(otr|ofos|oft|ocio)-aws-test-pipeline$") {
        $actualPipelines += $pipeline.name
        Write-Host "  Found: $($pipeline.name)" -ForegroundColor Gray
    }
}

if ($actualPipelines.Count -eq 0) {
    Write-Host "No matching pipelines found!" -ForegroundColor Red
    Write-Host "Listing all pipelines:" -ForegroundColor Yellow
    foreach ($pipeline in $pipelineList.pipelines) {
        Write-Host "  - $($pipeline.name)" -ForegroundColor Gray
    }
    exit 1
}

Write-Host ""
Write-Host "Triggering pipelines..." -ForegroundColor Yellow

foreach ($pipelineName in $actualPipelines) {
    Write-Host "  Triggering: $pipelineName" -ForegroundColor Magenta
    
    $null = aws codepipeline start-pipeline-execution --name $pipelineName --region $Region --profile $Profile --output json 2>&1
    
    if ($LASTEXITCODE -eq 0) {
        Write-Host "    Triggered successfully" -ForegroundColor Green
    } else {
        Write-Host "    Failed to trigger" -ForegroundColor Red
    }
}

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Pipelines Triggered!" -ForegroundColor Green
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Monitor progress in AWS CodePipeline console:" -ForegroundColor Yellow
Write-Host "  https://console.aws.amazon.com/codesuite/codepipeline/pipelines?region=$Region" -ForegroundColor White
Write-Host ""
Write-Host "The pipelines will run these stages:" -ForegroundColor Yellow
Write-Host "  1. Source - Pull latest code from repository" -ForegroundColor White
Write-Host "  2. Build - Run cdk synth to generate fresh templates" -ForegroundColor White
Write-Host "  3. Update - Self-mutate pipeline if needed" -ForegroundColor White
Write-Host "  4. Publish - Upload assets to S3 bootstrap bucket" -ForegroundColor White
Write-Host "  5. Deploy - Deploy all stacks with correct assets" -ForegroundColor White
