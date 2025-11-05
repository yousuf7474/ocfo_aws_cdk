param(
  [string]$AwsProfile = "mlrnd",
  [string]$Region = "us-east-1",
  [string]$Project = $env:PROJECT,
  [string]$Environment = $env:ENVIRONMENT,
  [switch]$Force
)

# Use Continue instead of Stop so errors don't halt the script
# The calling script (destroy.ps1) will handle overall error reporting
$ErrorActionPreference = "Continue"

# Validate required parameters
if ([string]::IsNullOrEmpty($Project)) {
  Write-Host "Error: PROJECT parameter is required or must be set in environment variable `$env:PROJECT" -ForegroundColor Red
  exit 1
}

if ([string]::IsNullOrEmpty($Environment)) {
  Write-Host "Error: ENVIRONMENT parameter is required or must be set in environment variable `$env:ENVIRONMENT" -ForegroundColor Red
  exit 1
}

# Build the prefix pattern: PROJECT-ENVIRONMENT
$bucketPrefix = "$Project-$Environment"
Write-Host "Searching for buckets with prefix: $bucketPrefix" -ForegroundColor Cyan

# Function to discover buckets matching the prefix
function Get-S3BucketsByPrefix {
  param([string]$Prefix)
  
  Write-Host "Discovering buckets with prefix: $Prefix" -ForegroundColor Yellow
  
  try {
    # List all buckets (Note: S3 buckets are global, not region-specific)
    $bucketsJson = aws s3api list-buckets --profile $AwsProfile --output json 2>&1
    if ($LASTEXITCODE -ne 0) {
      Write-Host "  Error listing buckets: $bucketsJson" -ForegroundColor Red
      return @()
    }
    
    $bucketsObj = $bucketsJson | ConvertFrom-Json
    $matchingBuckets = @()
    
    foreach ($bucket in $bucketsObj.Buckets) {
      if ($bucket.Name -like "$Prefix*") {
        $matchingBuckets += $bucket.Name
      }
    }
    
    return $matchingBuckets
  } catch {
    Write-Host "  Error discovering buckets: $_" -ForegroundColor Red
    return @()
  }
}

# Helper: write delete request JSON without BOM and call AWS CLI via file:// URI
function Invoke-DeleteBatch {
  param(
    [string]$BucketName,
    [array]$Batch
  )
  $deleteRequest = @{ Objects = $Batch }
  $deleteRequestJson = $deleteRequest | ConvertTo-Json -Compress -Depth 10
  $tempFile = [System.IO.Path]::GetTempFileName()
  try {
    $utf8NoBom = New-Object System.Text.UTF8Encoding $false
    [System.IO.File]::WriteAllText($tempFile, $deleteRequestJson, $utf8NoBom)

    # Use raw Windows path; AWS CLI accepts file://C:\path\file.json
    $fileUri = "file://$tempFile"

    return (aws s3api delete-objects --bucket $BucketName --delete $fileUri --profile $AwsProfile --region $Region --output json 2>&1)
  } finally {
    if (Test-Path $tempFile) { Remove-Item $tempFile -Force -ErrorAction SilentlyContinue }
  }
}

# Function to empty a bucket
function Remove-S3BucketContents {
  param([string]$BucketName)
  
  Write-Host "Emptying bucket: $BucketName" -ForegroundColor Yellow
  
  # Remove all object versions (including delete markers) with pagination
  try {
    $hasMoreVersions = $true
    $versionKeyMarker = $null
    $versionIdMarker = $null
    
    while ($hasMoreVersions) {
      $cmd = "aws s3api list-object-versions --bucket $BucketName --profile $AwsProfile --region $Region --output json"
      if ($versionKeyMarker) {
        $cmd += " --key-marker `"$versionKeyMarker`""
      }
      if ($versionIdMarker) {
        $cmd += " --version-id-marker `"$versionIdMarker`""
      }
      
      $versions = Invoke-Expression $cmd 2>&1
      if ($LASTEXITCODE -ne 0) {
        break
      }
      
      if ($versions) {
        $versionsObj = $versions | ConvertFrom-Json
        
        # Delete delete markers in batches
        if ($versionsObj.DeleteMarkers -and $versionsObj.DeleteMarkers.Count -gt 0) {
          Write-Host "    Found $($versionsObj.DeleteMarkers.Count) delete marker(s) to remove..." -ForegroundColor Gray
          $deleteObjects = @()
          foreach ($marker in $versionsObj.DeleteMarkers) {
            $deleteObjects += @{Key = $marker.Key; VersionId = $marker.VersionId}
          }
          
          # Delete in batches of 1000 (AWS limit)
          for ($i = 0; $i -lt $deleteObjects.Count; $i += 1000) {
            $batch = $deleteObjects[$i..([Math]::Min($i + 999, $deleteObjects.Count - 1))]
            $deleteResult = Invoke-DeleteBatch -BucketName $BucketName -Batch $batch
            if ($LASTEXITCODE -ne 0) {
              Write-Host "    Warning: Error deleting delete markers: $deleteResult" -ForegroundColor Yellow
            } else {
              try {
                $resultObj = $deleteResult | ConvertFrom-Json
                if ($resultObj.Errors -and $resultObj.Errors.Count -gt 0) {
                  Write-Host "    Warning: Some delete markers failed to delete: $($resultObj.Errors.Count) error(s)" -ForegroundColor Yellow
                  foreach ($errItem in $resultObj.Errors) {
                    Write-Host "      - Key: $($errItem.Key), Code: $($errItem.Code), Message: $($errItem.Message)" -ForegroundColor DarkYellow
                  }
                } else {
                  Write-Host "    Successfully deleted $($batch.Count) delete marker(s)" -ForegroundColor Green
                }
              } catch {
                Write-Host "    Warning: Could not parse delete response: $_" -ForegroundColor Yellow
              }
            }
          }
        }
        
        # Delete object versions in batches
        if ($versionsObj.Versions -and $versionsObj.Versions.Count -gt 0) {
          Write-Host "    Found $($versionsObj.Versions.Count) object version(s) to remove..." -ForegroundColor Gray
          $deleteObjects = @()
          foreach ($version in $versionsObj.Versions) {
            $deleteObjects += @{Key = $version.Key; VersionId = $version.VersionId}
          }
          
          # Delete in batches of 1000 (AWS limit)
          for ($i = 0; $i -lt $deleteObjects.Count; $i += 1000) {
            $batch = $deleteObjects[$i..([Math]::Min($i + 999, $deleteObjects.Count - 1))]
            $deleteResult = Invoke-DeleteBatch -BucketName $BucketName -Batch $batch
            if ($LASTEXITCODE -ne 0) {
              Write-Host "    Warning: Error deleting object versions: $deleteResult" -ForegroundColor Yellow
            } else {
              try {
                $resultObj = $deleteResult | ConvertFrom-Json
                if ($resultObj.Errors -and $resultObj.Errors.Count -gt 0) {
                  Write-Host "    Warning: Some object versions failed to delete: $($resultObj.Errors.Count) error(s)" -ForegroundColor Yellow
                  foreach ($errItem in $resultObj.Errors) {
                    Write-Host "      - Key: $($errItem.Key), Code: $($errItem.Code), Message: $($errItem.Message)" -ForegroundColor DarkYellow
                  }
                } else {
                  Write-Host "    Successfully deleted $($batch.Count) object version(s)" -ForegroundColor Green
                }
              } catch {
                Write-Host "    Warning: Could not parse delete response: $_" -ForegroundColor Yellow
              }
            }
          }
        }
        
        # Check if there are more versions to process
        $hasMoreVersions = $versionsObj.IsTruncated
        if ($hasMoreVersions) {
          $versionKeyMarker = $versionsObj.NextKeyMarker
          $versionIdMarker = $versionsObj.NextVersionIdMarker
        }
      } else {
        $hasMoreVersions = $false
      }
    }
  } catch {
    # Check if error is due to bucket not existing or access denied vs other errors
    if ($_ -match "NoSuchBucket|AccessDenied") {
      Write-Host "  No versions found or error listing versions: $_" -ForegroundColor Yellow
    } else {
      Write-Host "  Error listing versions: $_" -ForegroundColor Gray
    }
  }
  
  # Remove all objects (for non-versioned buckets or remaining objects) with pagination
  try {
    $hasMoreObjects = $true
    $continuationToken = $null
    
    while ($hasMoreObjects) {
      $cmd = "aws s3api list-objects-v2 --bucket $BucketName --profile $AwsProfile --region $Region --output json"
      if ($continuationToken) {
        $cmd += " --continuation-token `"$continuationToken`""
      }
      
      $objects = Invoke-Expression $cmd 2>&1
      if ($LASTEXITCODE -ne 0) {
        break
      }
      
      if ($objects) {
        $objectsObj = $objects | ConvertFrom-Json
        
        if ($objectsObj.Contents -and $objectsObj.Contents.Count -gt 0) {
          # Delete in batches of 1000 (AWS limit)
          for ($i = 0; $i -lt $objectsObj.Contents.Count; $i += 1000) {
            $batch = $objectsObj.Contents[$i..([Math]::Min($i + 999, $objectsObj.Contents.Count - 1))]
            $deleteRequest = @{
              Objects = $batch | ForEach-Object { @{Key = $_.Key} }
            }
            $deleteRequestJson = $deleteRequest | ConvertTo-Json -Compress
            aws s3api delete-objects --bucket $BucketName --delete $deleteRequestJson --profile $AwsProfile --region $Region 2>&1 | Out-Null
          }
        }
        
        # Check if there are more objects to process
        $hasMoreObjects = $objectsObj.IsTruncated
        if ($hasMoreObjects) {
          $continuationToken = $objectsObj.NextContinuationToken
        }
      } else {
        $hasMoreObjects = $false
      }
    }
  } catch {
    Write-Host "  No objects found or error listing objects: $_" -ForegroundColor Gray
  }
  
  # Also use s3 rm as a fallback to ensure current objects are deleted
  # Note: s3 rm doesn't delete versions, only current objects
  try {
    Write-Host "  Performing final cleanup of current objects..." -ForegroundColor Gray
    $rmResult = aws s3 rm "s3://$BucketName" --recursive --profile $AwsProfile --region $Region 2>&1
    if ($LASTEXITCODE -ne 0 -and $rmResult -notmatch "does not exist|NoSuchBucket") {
      Write-Host "  Warning during recursive delete: $rmResult" -ForegroundColor Yellow
    }
  } catch {
    Write-Host "  Error during recursive delete: $_" -ForegroundColor Gray
  }
  
  # Give AWS a moment to propagate deletions
  Start-Sleep -Seconds 2
  
  Write-Host "  Bucket emptying completed" -ForegroundColor Green
}

# Function to check for bucket deletion blockers
function Get-S3BucketDeletionBlockers {
  param([string]$BucketName)
  
  $blockers = @()
  
  # Check for replication configuration
  try {
    $replication = aws s3api get-bucket-replication --bucket $BucketName --profile $AwsProfile --region $Region 2>&1
    if ($LASTEXITCODE -eq 0 -and $replication) {
      $blockers += "Replication configuration exists"
    }
  } catch {
    # No replication is fine
  }
  
  # Check for lifecycle configuration
  try {
    $lifecycle = aws s3api get-bucket-lifecycle-configuration --bucket $BucketName --profile $AwsProfile --region $Region 2>&1
    if ($LASTEXITCODE -eq 0 -and $lifecycle) {
      $lifecycleObj = $lifecycle | ConvertFrom-Json
      if ($lifecycleObj.Rules) {
        $blockers += "Lifecycle configuration exists"
      }
    }
  } catch {
    # No lifecycle is fine
  }
  
  return $blockers
}

# Function to verify bucket is empty
function Test-S3BucketEmpty {
  param([string]$BucketName)
  
  Write-Host "  Verifying bucket is empty..." -ForegroundColor Yellow
  
  try {
    # Check for object versions (including delete markers)
    $versions = aws s3api list-object-versions --bucket $BucketName --profile $AwsProfile --region $Region --output json 2>&1
    if ($LASTEXITCODE -eq 0 -and $versions) {
      try {
        $versionsObj = $versions | ConvertFrom-Json
        $versionCount = 0
        $markerCount = 0
        
        if ($versionsObj.Versions) { $versionCount = $versionsObj.Versions.Count }
        if ($versionsObj.DeleteMarkers) { $markerCount = $versionsObj.DeleteMarkers.Count }
        
        if ($versionCount -gt 0 -or $markerCount -gt 0) {
          Write-Host "  Warning: Bucket still contains $versionCount version(s) and $markerCount delete marker(s)" -ForegroundColor Yellow
          Write-Host "  Attempting to retry deletion..." -ForegroundColor Yellow
          # Retry emptying one more time
          Remove-S3BucketContents -BucketName $BucketName
          # Check again after retry
          Start-Sleep -Seconds 3
          $versionsRetry = aws s3api list-object-versions --bucket $BucketName --profile $AwsProfile --region $Region --output json 2>&1
          if ($LASTEXITCODE -eq 0) {
            $versionsRetryObj = $versionsRetry | ConvertFrom-Json
            $versionCountRetry = 0
            $markerCountRetry = 0
            if ($versionsRetryObj.Versions) { $versionCountRetry = $versionsRetryObj.Versions.Count }
            if ($versionsRetryObj.DeleteMarkers) { $markerCountRetry = $versionsRetryObj.DeleteMarkers.Count }
            if ($versionCountRetry -gt 0 -or $markerCountRetry -gt 0) {
              Write-Host "  Warning: Bucket still has $versionCountRetry version(s) and $markerCountRetry delete marker(s) after retry" -ForegroundColor Red
              Write-Host "  You may need to manually empty the bucket via AWS Console or use:" -ForegroundColor Yellow
              Write-Host "    aws s3api delete-objects --bucket $BucketName --delete file://delete-all.json" -ForegroundColor Gray
              return $false
            }
          }
        }
      } catch {
        # If we can't parse, assume it's empty or try to proceed
        Write-Host "  Warning: Could not parse version listing, proceeding with verification..." -ForegroundColor Yellow
      }
    } elseif ($LASTEXITCODE -ne 0 -and $versions -match "NoSuchBucket|AccessDenied") {
      Write-Host "  Bucket does not exist or access denied, skipping verification" -ForegroundColor Yellow
      return $false
    }
    
    # Check for regular objects
    $objects = aws s3api list-objects-v2 --bucket $BucketName --profile $AwsProfile --region $Region --output json 2>&1
    if ($LASTEXITCODE -eq 0 -and $objects) {
      try {
        $objectsObj = $objects | ConvertFrom-Json
        if ($objectsObj.Contents -and $objectsObj.Contents.Count -gt 0) {
          Write-Host "  Warning: Bucket still contains $($objectsObj.Contents.Count) object(s)" -ForegroundColor Red
          return $false
        }
      } catch {
        # If we can't parse, assume empty
      }
    }
    
    Write-Host "  Bucket is empty" -ForegroundColor Green
    return $true
  } catch {
    Write-Host "  Warning: Could not verify bucket empty status: $_" -ForegroundColor Yellow
    # If verification fails, we'll still try to delete (might work)
    return $true
  }
}

# Function to delete a bucket
function Remove-S3Bucket {
  param([string]$BucketName)
  
  Write-Host "Deleting bucket: $BucketName" -ForegroundColor Cyan
  
  # Verify bucket is empty first
  $isEmpty = Test-S3BucketEmpty -BucketName $BucketName
  if (-not $isEmpty) {
    Write-Host "  Warning: Bucket verification indicates it may not be empty" -ForegroundColor Yellow
    Write-Host "  Attempting deletion anyway (may succeed if verification had false positive)..." -ForegroundColor Yellow
    # Continue with deletion attempt - sometimes verification can be wrong due to eventual consistency
  }
  
  # Check for common deletion blockers
  $blockers = Get-S3BucketDeletionBlockers -BucketName $BucketName
  if ($blockers.Count -gt 0) {
    Write-Host "  Warning: Bucket has deletion blockers:" -ForegroundColor Yellow
    foreach ($blocker in $blockers) {
      Write-Host "    - $blocker" -ForegroundColor Yellow
    }
    Write-Host "  Attempting deletion anyway..." -ForegroundColor Yellow
  }
  
  try {
    $deleteResult = aws s3api delete-bucket --bucket $BucketName --profile $AwsProfile --region $Region 2>&1
    if ($LASTEXITCODE -eq 0) {
      Write-Host "  Bucket deleted successfully" -ForegroundColor Green
      return $true
    } else {
      Write-Host "  Failed to delete bucket. Error: $deleteResult" -ForegroundColor Red
      return $false
    }
  } catch {
    Write-Host "  Error deleting bucket: $_" -ForegroundColor Red
    return $false
  }
}

# Main execution
Write-Host "Using profile: $AwsProfile, Region: $Region" -ForegroundColor Cyan
Write-Host ""

# Discover buckets matching the prefix
$buckets = Get-S3BucketsByPrefix -Prefix $bucketPrefix

if ($buckets.Count -eq 0) {
  Write-Host "No buckets found with prefix: $bucketPrefix" -ForegroundColor Yellow
  exit 0
}

Write-Host "Found $($buckets.Count) bucket(s) matching prefix '$bucketPrefix':" -ForegroundColor Cyan
foreach ($bucket in $buckets) {
  Write-Host "  - $bucket" -ForegroundColor Gray
}
Write-Host ""

# Confirm before proceeding (unless Force flag is set)
if (-not $Force) {
  $confirmation = Read-Host "Do you want to delete these $($buckets.Count) bucket(s)? (yes/no)"
  if ($confirmation -ne "yes") {
    Write-Host "Cleanup cancelled." -ForegroundColor Yellow
    exit 0
  }
} else {
  Write-Host "Force flag set - proceeding without confirmation" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Starting cleanup of $($buckets.Count) S3 buckets..." -ForegroundColor Cyan
Write-Host ""

$successCount = 0
$failCount = 0

foreach ($bucket in $buckets) {
  Write-Host "Processing: $bucket" -ForegroundColor White
  Write-Host "-------------------" -ForegroundColor White
  
  # Check if bucket exists
  aws s3api head-bucket --bucket $bucket --profile $AwsProfile --region $Region 2>&1 | Out-Null
  if ($LASTEXITCODE -ne 0) {
    Write-Host "  Bucket does not exist or is not accessible, skipping..." -ForegroundColor Yellow
    $failCount++
    Write-Host ""
    continue
  }
  
  try {
    # Step 1: Empty the bucket
    Remove-S3BucketContents -BucketName $bucket
    
    # Step 2: Delete the bucket
    $deleted = Remove-S3Bucket -BucketName $bucket
    
    if ($deleted) {
      $successCount++
    } else {
      $failCount++
    }
  } catch {
    Write-Host "  Error processing bucket: $_" -ForegroundColor Red
    $failCount++
  }
  
  Write-Host ""
}

Write-Host "===========================================" -ForegroundColor Cyan
Write-Host "Cleanup Summary:" -ForegroundColor Cyan
Write-Host "  Successfully processed: $successCount" -ForegroundColor Green
Write-Host "  Failed/Skipped: $failCount" -ForegroundColor $(if ($failCount -gt 0) { "Red" } else { "Green" })
Write-Host "===========================================" -ForegroundColor Cyan

# Exit with non-zero code if any buckets failed, but don't throw exception
# This allows the calling script to continue even if some buckets fail
if ($failCount -gt 0) {
  exit 1
} else {
  exit 0
}
