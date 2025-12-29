# PowerShell script to check Bedrock Knowledge Base storage configuration

param(
    [Parameter(Mandatory=$true)]
    [string]$KbName,
    
    [Parameter(Mandatory=$false)]
    [string]$Profile = "ocfo_prod",
    
    [Parameter(Mandatory=$false)]
    [string]$Region = "us-east-1"
)

Write-Host "Checking KB storage configuration..." -ForegroundColor Cyan
Write-Host "KB Name: $KbName" -ForegroundColor Yellow
Write-Host "Profile: $Profile" -ForegroundColor Yellow
Write-Host "Region: $Region" -ForegroundColor Yellow
Write-Host ""

# List all KBs to find the one we want
Write-Host "Listing knowledge bases..." -ForegroundColor Cyan
$kbList = aws bedrock-agent list-knowledge-bases --profile $Profile --region $Region | ConvertFrom-Json

$kbFound = $null
foreach ($kb in $kbList.knowledgeBaseSummaries) {
    if ($kb.name -eq $KbName) {
        $kbFound = $kb
        break
    }
}

if (-not $kbFound) {
    Write-Host "ERROR: Knowledge base '$KbName' not found!" -ForegroundColor Red
    exit 1
}

Write-Host "Found KB ID: $($kbFound.knowledgeBaseId)" -ForegroundColor Green
Write-Host ""

# Get full KB details
Write-Host "Getting KB details..." -ForegroundColor Cyan
$kbDetails = aws bedrock-agent get-knowledge-base --knowledge-base-id $kbFound.knowledgeBaseId --profile $Profile --region $Region | ConvertFrom-Json

$storageConfig = $kbDetails.knowledgeBase.storageConfiguration
$storageType = $storageConfig.type

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "Storage Configuration:" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "Type: $storageType" -ForegroundColor $(if ($storageType -eq "S3_VECTORS") { "Green" } else { "Red" })

if ($storageType -eq "S3_VECTORS") {
    $indexArn = $storageConfig.s3VectorsConfiguration.indexArn
    Write-Host "Index ARN: $indexArn" -ForegroundColor Green
} else {
    Write-Host ""
    Write-Host "Full Storage Config:" -ForegroundColor Yellow
    $storageConfig | ConvertTo-Json -Depth 10
}

Write-Host ""
Write-Host "Full KB Details:" -ForegroundColor Cyan
$kbDetails.knowledgeBase | ConvertTo-Json -Depth 10

