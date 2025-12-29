# Helper Scripts

This directory contains utility scripts for managing AWS Connect resources, CloudFormation stacks, CDK deployments, and AWS infrastructure cleanup.

## Overview

These scripts help with:
- **Deployment**: Automated CDK deployment with environment configuration
- **Cleanup**: Removing resources, stacks, and S3 buckets
- **Maintenance**: Fixing CDK permission issues and seeding SSM parameters

---

## Scripts

### 1. `run-cdk-deploy.ps1`

**Purpose**: Comprehensive CDK deployment script that sets up all required environment variables and deploys CDK stacks.

**What it does**:
- Sets AWS profile, account, and region environment variables
- Configures KMS keys for all Connect instances (OTR, OFT, OFOS, OCIO)
- Sets Connect instance IDs and ARNs
- Configures Bedrock Knowledge Base IDs
- Creates Python virtual environment if needed
- Runs CDK bootstrap, synth, and deploy

**How to run**:
```powershell
.\run-cdk-deploy.ps1
```

**Parameters**: None (all configuration is embedded in the script)

**Inputs**:
- AWS profile `scai_stage` must be configured
- Python and CDK CLI must be installed
- Must be run from project root directory

**Outputs**:
- Deploys all CDK stacks to AWS
- Creates/updates CloudFormation stacks in the account

**How it helps**:
- Automates the entire CDK deployment process
- Ensures all required environment variables are set correctly
- Reduces manual configuration errors

---

### 2. `deploy-commands.ps1`

**Purpose**: Simplified CDK deployment script with basic environment setup.

**What it does**:
- Sets AWS profile, account, and region
- Configures KMS keys for all instances
- Runs CDK bootstrap, synth, and deploy sequentially

**How to run**:
```powershell
.\deploy-commands.ps1
```

**Parameters**: None

**Inputs**:
- AWS profile `scai_stage` must be configured
- Must be run from project root (changes to `infra` directory)

**Outputs**:
- CDK deployment output

**How it helps**:
- Quick deployment script without virtual environment management
- Useful for quick deployments when environment is already set up

---

### 3. `deploy-commands-fixed.ps1`

**Purpose**: Fixed version of `deploy-commands.ps1` that addresses jsii permission issues.

**What it does**:
- Same as `deploy-commands.ps1` but with jsii warning suppression
- Sets `JSII_SILENCE_WARNING_DEPRECATED_NODE_VERSION` environment variable

**How to run**:
```powershell
.\deploy-commands-fixed.ps1
```

**Parameters**: None

**Inputs**: Same as `deploy-commands.ps1`

**Outputs**: Same as `deploy-commands.ps1`

**How it helps**:
- Resolves Node.js version warnings during CDK operations
- More stable deployment experience

---

### 4. `fix-cdk-permissions.ps1`

**Purpose**: Fixes common CDK/jsii permission issues on Windows.

**What it does**:
- Clears Python cache
- Clears jsii cache from `%APPDATA%\jsii`
- Reinstalls `aws-cdk-lib` and dependencies
- Sets environment variables to suppress warnings
- Provides troubleshooting guidance

**How to run**:
```powershell
.\fix-cdk-permissions.ps1
```

**Parameters**: None

**Inputs**:
- Python must be installed
- pip must be available

**Outputs**:
- Cleared caches
- Reinstalled CDK packages
- Troubleshooting instructions

**How it helps**:
- Resolves permission errors when running CDK commands
- Fixes jsii-related issues on Windows
- Provides next steps if issues persist

---

### 5. `seed-ssm-parameters.ps1`

**Purpose**: Seeds SSM Parameter Store with Connect instance IDs/ARNs and Bedrock Knowledge Base ARNs before CDK deployment.

**What it does**:
- Creates SSM parameters for Connect instance IDs and ARNs (OTR, OFT, OFOS, OCIO)
- Creates SSM parameters for Bedrock Knowledge Base ARNs
- Verifies parameters were created successfully

**How to run**:
```powershell
# With default profile (scai_stage) and region (us-east-1)
.\seed-ssm-parameters.ps1

# With custom profile and region
.\seed-ssm-parameters.ps1 -Profile "my-profile" -Region "us-west-2"
```

**Parameters**:
- `-Profile` (string, optional): AWS profile to use (default: `scai_stage`)
- `-Region` (string, optional): AWS region (default: `us-east-1`)

**Inputs**:
- AWS CLI must be installed and configured
- AWS profile must have permissions to write SSM parameters

**Outputs**:
- SSM parameters created in Parameter Store:
  - `/connect/{instance}/dev/instance/id`
  - `/connect/{instance}/dev/instance/arn`
  - `/connect/{instance}/dev/bedrock/kb/{kb}/arn`
- Verification report showing created parameters

**How it helps**:
- Prepares SSM Parameter Store for CDK deployments
- Ensures required parameters exist before infrastructure deployment
- Must be run before `run-cdk-deploy.ps1`

---

### 6. `delete_cloudformation_stacks.py`

**Purpose**: Deletes CloudFormation stacks in proper dependency order to avoid conflicts.

**What it does**:
- Deletes stacks in reverse dependency order:
  1. Flows (highest level, depend on everything)
  2. Modules (depend on external-refs, lex-bots, etc.)
  3. External references
  4. Lex bots
  5. Queues, Lambda, Hours, InQueue
  6. Instance params, DynamoDB
  7. Pipeline (foundational)
- Waits for each stack deletion to complete
- Handles stacks that don't exist gracefully

**How to run**:
```powershell
# Dry run (preview what would be deleted)
python delete_cloudformation_stacks.py --dry-run

# Actual deletion
python delete_cloudformation_stacks.py

# With custom region and profile
python delete_cloudformation_stacks.py --region us-west-2 --profile my-profile

# Parallel deletion within phases (not recommended)
python delete_cloudformation_stacks.py --parallel

# Custom timeout
python delete_cloudformation_stacks.py --timeout 7200
```

**Parameters**:
- `--dry-run` (flag): Perform a dry run without actually deleting stacks
- `--region` (string, optional): AWS region (default: `us-east-1`)
- `--profile` (string, optional): AWS profile to use (default: default profile)
- `--parallel` (flag): Delete stacks in parallel within each phase (not recommended due to dependencies)
- `--timeout` (integer, optional): Timeout in seconds for waiting for stack deletion (default: `3600`)

**Inputs**:
- AWS credentials configured
- List of stack names hardcoded in script (can be modified)

**Outputs**:
- Console output showing deletion progress
- Summary report with:
  - Total stacks processed
  - Successful deletions
  - Failed deletions
  - Skipped stacks (not found)
  - Total time elapsed

**How it helps**:
- Safely removes all CDK-deployed infrastructure
- Prevents dependency conflicts by deleting in correct order
- Useful for complete environment cleanup

---

### 7. `remove_connect_resources.py`

**Purpose**: Removes hours of operations, queues, and prompts from AWS Connect instances.

**What it does**:
- Identifies CDK-deployed resources by naming patterns (instance prefixes, project prefixes)
- Removes resources in proper order:
  1. Prompts (skipped - not deleted)
  2. Queues (may reference hours of operations)
  3. Hours of Operations (may be referenced by queues)
- Handles resource dependencies (removes queue references from routing profiles)
- Retries deletion for resources in use

**How to run**:
```powershell
# Dry run (preview what would be deleted)
python remove_connect_resources.py --dry-run

# Delete only CDK-deployed resources
python remove_connect_resources.py

# Delete ALL non-default resources
python remove_connect_resources.py --all
```

**Parameters**:
- `--dry-run` (flag): Perform a dry run without actually deleting resources
- `--all` (flag): Delete ALL non-default resources (not just CDK-deployed ones)

**Inputs**:
- AWS profile `scai_stage` must be configured
- Connect instance mappings hardcoded in script

**Outputs**:
- Console output showing deletion progress per instance
- Summary report with:
  - Prompts found/skipped
  - Queues found/deleted/skipped
  - Hours of operations found/deleted/skipped

**How it helps**:
- Cleans up Connect resources before stack deletion
- Handles resource dependencies automatically
- Preserves default AWS Connect resources

---

### 8. `delete_routing_profiles.py`

**Purpose**: Deletes routing profiles from AWS Connect instances.

**What it does**:
- Lists all routing profiles for configured Connect instances
- Deletes specified profiles (DefaultRoutingProfile, Default Routing Profile)
- Optionally deletes all non-default profiles with `--all` flag
- Preserves "Basic Routing Profile"

**How to run**:
```powershell
# Dry run (preview what would be deleted)
python delete_routing_profiles.py --dry-run

# Delete default routing profiles only
python delete_routing_profiles.py

# Delete ALL routing profiles (except Basic Routing Profile)
python delete_routing_profiles.py --all
```

**Parameters**:
- `--dry-run` (flag): Perform a dry run without actually deleting resources
- `--all` (flag): Delete ALL routing profiles (not just default ones)

**Inputs**:
- AWS profile `scai_stage` must be configured
- Connect instance mappings hardcoded in script

**Outputs**:
- Console output showing deletion progress
- Summary report with deleted/skipped counts

**How it helps**:
- Removes routing profiles that may block stack deletion
- Useful for cleanup before infrastructure removal

---

### 9. `remove_cdk_resources.py`

**Purpose**: Removes CDK-deployed modules and flows from AWS Connect instances.

**What it does**:
- Identifies CDK-deployed resources by naming patterns:
  - Instance prefixes: `ocio-aws-`, `oft-aws-`, `ofos-aws-`, `otr-aws-`
  - Project prefixes: `OCIO-`, `OFOS-`, `OFT-`, `OCFO-`, `OTR-`
- Deletes contact flows and contact flow modules
- Preserves default AWS Connect resources

**How to run**:
```powershell
# Dry run (preview what would be deleted)
python remove_cdk_resources.py --dry-run

# Delete CDK-deployed flows and modules
python remove_cdk_resources.py
```

**Parameters**:
- `--dry-run` (flag): Perform a dry run without actually deleting resources

**Inputs**:
- AWS profile `scai_stage` must be configured
- Connect instance mappings hardcoded in script

**Outputs**:
- Console output showing deletion progress per instance
- Summary report with:
  - Flows found/deleted/skipped
  - Modules found/deleted/skipped

**How it helps**:
- Removes CDK-deployed flows and modules before stack deletion
- Prevents dependency issues during cleanup

---

### 10. `delete_s3_buckets.py`

**Purpose**: Deletes multiple S3 buckets and all their contents.

**What it does**:
- Matches bucket names against wildcard patterns
- Deletes all objects and versions from buckets
- Deletes empty buckets
- Handles versioned and non-versioned buckets

**How to run**:
```powershell
python delete_s3_buckets.py
```

**Parameters**: None (bucket patterns are hardcoded in script)

**Inputs**:
- AWS profile `scai_stage` must be configured
- Bucket patterns defined in script:
  - `cdk-hnb659fds-assets-*`
  - `codepipeline-*`
  - `*-connect-artifacts-*`
  - `*-pipelineartifactsbucket-*`

**Outputs**:
- Console output showing deletion progress
- Summary report with success/failure counts

**How it helps**:
- Cleans up CDK asset buckets and pipeline artifacts
- Removes all S3 resources created during deployment
- Useful for complete environment cleanup

---

## Common Workflows

### Full Environment Cleanup

1. Remove Connect resources:
   ```powershell
   python remove_connect_resources.py --dry-run  # Preview
   python remove_connect_resources.py
   python remove_cdk_resources.py --dry-run
   python remove_cdk_resources.py
   python delete_routing_profiles.py --dry-run
   python delete_routing_profiles.py --all
   ```

2. Delete CloudFormation stacks:
   ```powershell
   python delete_cloudformation_stacks.py --dry-run
   python delete_cloudformation_stacks.py
   ```

3. Delete S3 buckets:
   ```powershell
   python delete_s3_buckets.py
   ```

### Fresh Deployment

1. Seed SSM parameters:
   ```powershell
   .\seed-ssm-parameters.ps1
   ```

2. Deploy CDK stacks:
   ```powershell
   .\run-cdk-deploy.ps1
   ```

### Troubleshooting CDK Issues

1. Fix permissions:
   ```powershell
   .\fix-cdk-permissions.ps1
   ```

2. Try deployment again:
   ```powershell
   .\deploy-commands-fixed.ps1
   ```

---

## Requirements

- **Python 3.x**: Required for Python scripts
- **PowerShell**: Required for `.ps1` scripts (Windows)
- **AWS CLI**: Required for SSM parameter seeding
- **CDK CLI**: Required for deployment scripts
- **AWS Credentials**: Configured via profiles or environment variables

---

## Notes

- All scripts use AWS profile `scai_stage` by default (except where specified)
- Region defaults to `us-east-1` in most scripts
- Dry-run mode is available for most destructive operations
- Scripts include hardcoded instance IDs and ARNs - update these if your instances differ
- Always use `--dry-run` first to preview changes before actual deletion

