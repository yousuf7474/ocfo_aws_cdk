# PowerShell script to convert ShortMusic.wav to MP3 format for AWS Connect compatibility
# AWS Connect requires audio files in MP3 format or WAV with specific encoding (PCM, 8kHz/16kHz, mono, 16-bit)
# MP3 format is recommended for better compatibility

param(
    [string]$InputFile = "assets\audio\ShortMusic.wav",
    [string]$OutputFile = "assets\audio\ShortMusic.mp3"
)

Write-Host "Converting audio file for AWS Connect compatibility..." -ForegroundColor Cyan
Write-Host "Input: $InputFile" -ForegroundColor Yellow
Write-Host "Output: $OutputFile" -ForegroundColor Yellow

# Check if ffmpeg is available (recommended method)
$ffmpegAvailable = $false
try {
    $null = Get-Command ffmpeg -ErrorAction Stop
    $ffmpegAvailable = $true
    Write-Host "Found ffmpeg - using for conversion..." -ForegroundColor Green
} catch {
    Write-Host "ffmpeg not found. Checking for alternative methods..." -ForegroundColor Yellow
}

if ($ffmpegAvailable) {
    # Use ffmpeg to convert WAV to MP3
    # Format: MP3, 128kbps bitrate (good quality for voice/music prompts)
    ffmpeg -i $InputFile -codec:a libmp3lame -b:a 128k -ar 16000 -ac 1 $OutputFile
    
    if ($LASTEXITCODE -eq 0) {
        Write-Host "`nConversion successful!" -ForegroundColor Green
        Write-Host "File created: $OutputFile" -ForegroundColor Green
        Write-Host "`nNext steps:" -ForegroundColor Cyan
        Write-Host "1. Update infra/stacks/external_refs_stack.py to use 'ShortMusic.mp3'" -ForegroundColor White
        Write-Host "2. Redeploy your CDK stack" -ForegroundColor White
    } else {
        Write-Host "`nConversion failed. Please check the error messages above." -ForegroundColor Red
        exit 1
    }
} else {
    Write-Host "`nffmpeg is not installed. Please install it to convert audio files." -ForegroundColor Red
    Write-Host "`nInstallation options:" -ForegroundColor Yellow
    Write-Host "1. Using Chocolatey: choco install ffmpeg" -ForegroundColor White
    Write-Host "2. Using winget: winget install ffmpeg" -ForegroundColor White
    Write-Host "3. Download from: https://ffmpeg.org/download.html" -ForegroundColor White
    Write-Host "`nAlternative: Use an online converter or audio editing software to convert:" -ForegroundColor Yellow
    Write-Host "- Format: MP3" -ForegroundColor White
    Write-Host "- Bitrate: 128 kbps (or higher)" -ForegroundColor White
    Write-Host "- Sample rate: 16 kHz (or 8 kHz)" -ForegroundColor White
    Write-Host "- Channels: Mono" -ForegroundColor White
    exit 1
}

