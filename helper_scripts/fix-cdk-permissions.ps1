# Fix CDK Permission Issues on Windows
# This script addresses common CDK/jsii permission errors

Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "Fixing CDK Permission Issues" -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan

# Solution 1: Clear jsii cache and reinstall
Write-Host "`n[1/4] Clearing Python cache..." -ForegroundColor Yellow
python -m pip cache purge

Write-Host "`n[2/4] Clearing jsii cache..." -ForegroundColor Yellow
$jsiiCachePath = "$env:APPDATA\jsii"
if (Test-Path $jsiiCachePath) {
    Remove-Item -Path $jsiiCachePath -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "Cleared jsii cache at: $jsiiCachePath" -ForegroundColor Green
} else {
    Write-Host "No jsii cache found" -ForegroundColor Gray
}

# Solution 2: Reinstall aws-cdk-lib and dependencies
Write-Host "`n[3/4] Reinstalling aws-cdk-lib..." -ForegroundColor Yellow
python -m pip uninstall -y aws-cdk-lib aws-cdk 2>$null
python -m pip install --upgrade --force-reinstall aws-cdk-lib

# Solution 3: Set environment variable to suppress warnings
Write-Host "`n[4/4] Setting environment variables..." -ForegroundColor Yellow
$env:JSII_SILENCE_WARNING_DEPRECATED_NODE_VERSION = 'true'

# Solution 4: Try running as administrator (if needed)
Write-Host "`n=========================================" -ForegroundColor Cyan
Write-Host "Next Steps:" -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "1. If the issue persists, try running PowerShell as Administrator" -ForegroundColor Yellow
Write-Host "2. Check if antivirus is blocking access to:" -ForegroundColor Yellow
Write-Host "   - $env:APPDATA\jsii" -ForegroundColor Gray
Write-Host "   - Python site-packages\jsii" -ForegroundColor Gray
Write-Host "3. Temporarily disable antivirus and try again" -ForegroundColor Yellow
Write-Host "4. If still failing, try:" -ForegroundColor Yellow
Write-Host "   python -m pip install --upgrade --force-reinstall jsii" -ForegroundColor Gray

Write-Host "`n=========================================" -ForegroundColor Green
Write-Host "Cache cleared and packages reinstalled!" -ForegroundColor Green
Write-Host "=========================================" -ForegroundColor Green

