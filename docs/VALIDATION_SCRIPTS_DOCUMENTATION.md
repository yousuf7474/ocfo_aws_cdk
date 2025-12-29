# Validation Scripts Documentation

## Overview

The validation scripts in the `cleanup/` directory help developers verify that deployed CDK infrastructure matches the exported resource definitions. These scripts compare local resource definitions (in `resources/`) with actual deployed AWS resources, identifying discrepancies, missing resources, and configuration differences.

**Purpose**: After deploying CDK stacks, use these validation scripts to ensure:
- All expected resources are deployed
- Resource configurations match exported definitions
- Dependencies are correctly resolved
- No resources are missing or misconfigured

---

## Available Validation Scripts

### 1. Connect Resources Validator
**Script**: `cleanup/validate_connect_resources.py`

**Validates**: Amazon Connect resources including:
- Contact Flows
- Contact Flow Modules
- Queues
- Hours of Operation
- Routing Profiles
- Prompts

**Output**: `cleanup/connect_validation_report.json`

### 2. Lambda Functions Validator
**Script**: `cleanup/validate_lambdas.py`

**Validates**: AWS Lambda functions including:
- Function existence
- Runtime configuration
- Handler configuration
- Timeout and memory settings
- Environment variables
- VPC configuration
- IAM role references

**Output**: `cleanup/lambdas_validation_report.json`

### 3. Lex Bots Validator
**Script**: `cleanup/validate_lexbots.py`

**Validates**: Amazon Lex V2 bots including:
- Bot existence and configuration
- Intents and their configurations
- Slots and slot configurations
- Utterances
- Bedrock Knowledge Base associations
- Bot aliases

**Output**: `cleanup/lexbots_validation_report.json`

---

## When to Use Validation Scripts

Run validation scripts:

1. **After CDK Deployment**: Verify that all resources were deployed correctly
2. **After Resource Updates**: Confirm updates were applied correctly
3. **Before Production Deployment**: Ensure production matches expected state
4. **Troubleshooting**: Identify discrepancies between expected and actual state
5. **CI/CD Integration**: Include in deployment pipelines for automated validation

---

## Usage

### Prerequisites

- **AWS CLI**: Configured with appropriate credentials
- **Python 3.11+**: Required for running validation scripts
- **Resources Folder**: Must have exported resources in `resources/` directory
- **AWS Permissions**: Read access to Connect, Lambda, and Lex resources

### Running Validation Scripts

#### Connect Resources Validation

```powershell
# Basic validation (discovers instances by alias)
python cleanup\validate_connect_resources.py --region us-east-1 --aws-profile ocfo_test

# With explicit instance ARNs
python cleanup\validate_connect_resources.py `
  --instance-arn "ocio-aws-test=arn:aws:connect:us-east-1:123456789:instance/abc-123,oft-aws-test=arn:aws:connect:us-east-1:123456789:instance/def-456" `
  --region us-east-1 `
  --aws-profile ocfo_test

# With custom resources path
python cleanup\validate_connect_resources.py `
  --resources-path "C:\path\to\resources" `
  --region us-east-1 `
  --aws-profile ocfo_test
```

**Parameters**:
- `--instance-arn`: Instance ARN mapping in format `alias1=arn1,alias2=arn2` (optional, will discover by alias if not provided)
- `--region`: AWS region (default: `us-east-1`)
- `--aws-profile`: AWS profile name (optional)
- `--account-id`: AWS account ID for display purposes (optional)
- `--resources-path`: Path to resources directory (default: `../resources`)

#### Lambda Functions Validation

```powershell
# Basic validation
python cleanup\validate_lambdas.py --region us-east-1 --aws-profile ocfo_test

# With custom resources path
python cleanup\validate_lambdas.py `
  --resources-path "C:\path\to\resources" `
  --region us-east-1 `
  --aws-profile ocfo_test
```

**Parameters**:
- `--region`: AWS region (default: `us-east-1`)
- `--aws-profile`: AWS profile name (optional)
- `--account-id`: AWS account ID for display purposes (optional)
- `--resources-path`: Path to resources directory (default: `../resources`)

#### Lex Bots Validation

```powershell
# Basic validation (without KB validation)
python cleanup\validate_lexbots.py --region us-east-1 --aws-profile ocfo_test

# With Bedrock KB validation
python cleanup\validate_lexbots.py `
  --bedrock-kb-arn "KB123456789" "arn:aws:bedrock:us-east-1:123456789:knowledge-base/KB987654321" `
  --region us-east-1 `
  --aws-profile ocfo_test

# With custom resources path
python cleanup\validate_lexbots.py `
  --resources-path "C:\path\to\resources" `
  --region us-east-1 `
  --aws-profile ocfo_test
```

**Parameters**:
- `--bedrock-kb-arn`: Bedrock Knowledge Base ARNs or IDs (can provide multiple, optional)
- `--region`: AWS region (default: `us-east-1`)
- `--aws-profile`: AWS profile name (optional)
- `--account-id`: AWS account ID for display purposes (optional)
- `--resources-path`: Path to resources directory (default: `../resources`)

---

## Understanding Validation Results

### Validation Statuses

Each resource receives a validation status:

- **`OK`**: Resource exists and configuration matches
- **`MISSING`**: Resource not found in deployed environment
- **`NAME_CHANGED`**: Resource exists but name differs
- **`CONFIG_DIFF`**: Resource exists but configuration differs
- **`ENV_MISSING`**: Lambda environment variable missing
- **`SLOT_MISSING`**: Lex intent slot missing
- **`UTTERANCE_DIFF`**: Lex intent utterances differ
- **`KB_MISSING`**: Bedrock Knowledge Base reference missing

### Report Structure

All validation scripts generate JSON reports with the following structure:

```json
{
  "generated_at": "2025-12-26T11:17:41.855243",
  "summary": {
    "total_resources": 127,
    "ok": 73,
    "missing": 16,
    "config_diff": 38
  },
  "resources": {
    "ok": [...],
    "missing": [...],
    "errors": [...]
  }
}
```

**Summary Fields**:
- `total_resources`: Total number of resources validated
- `ok`: Number of resources that match perfectly
- `missing`: Number of resources not found in deployment
- `config_diff`: Number of resources with configuration differences

---

## Validation Details

### Connect Resources Validation

#### What Gets Validated

1. **Contact Flows**:
   - Flow existence
   - Flow name matching
   - Flow type (CONTACT_FLOW, CUSTOMER_QUEUE, etc.)
   - Flow content structure

2. **Contact Flow Modules**:
   - Module existence
   - Module name matching
   - Module content structure

3. **Queues**:
   - Queue existence
   - Queue name matching
   - Hours of operation references
   - Queue configuration

4. **Hours of Operation**:
   - Hours existence
   - Hours name matching
   - Hours configuration (days, times, timezone)

5. **Routing Profiles**:
   - Profile existence
   - Profile name matching
   - Queue associations
   - Media concurrency settings

6. **Prompts**:
   - Prompt existence
   - Prompt name matching
   - Audio file associations

#### Common Issues Found

- **Missing Flows**: Flows defined in exports but not deployed
- **Name Mismatches**: Resources deployed with different names
- **Configuration Drift**: Resources modified manually after deployment
- **Missing Dependencies**: Referenced resources (queues, hours) not found

### Lambda Functions Validation

#### What Gets Validated

1. **Function Existence**: Function exists in AWS
2. **Runtime**: Python version matches (e.g., `python3.11`)
3. **Handler**: Handler path matches exported configuration
4. **Timeout**: Timeout value matches
5. **Memory**: Memory size matches
6. **Environment Variables**: All environment variables present and match
7. **VPC Configuration**: VPC settings match (if applicable)
8. **IAM Role**: IAM role ARN matches

#### Common Issues Found

- **Missing Functions**: Lambda functions not deployed
- **Runtime Mismatch**: Different Python runtime version
- **Environment Variable Differences**: Missing or different env vars
- **Configuration Drift**: Settings changed manually after deployment

### Lex Bots Validation

#### What Gets Validated

1. **Bot Existence**: Bot exists in AWS
2. **Bot Configuration**: Bot settings match exported configuration
3. **Intents**: All intents present with correct configuration
4. **Slots**: All slots present for each intent
5. **Utterances**: Intent utterances match exported definitions
6. **Bedrock KB Associations**: Knowledge base references are valid (if KB ARNs provided)
7. **Bot Aliases**: Alias configurations match

#### Common Issues Found

- **Missing Bots**: Bots not deployed
- **Missing Intents**: Intents defined in exports but not in deployed bot
- **Missing Slots**: Slots defined in exports but not in deployed intent
- **Utterance Differences**: Utterances differ between export and deployment
- **Invalid KB References**: Bedrock KB references point to non-existent KBs

---

## Interpreting Results

### OK Status

Resources with `OK` status are correctly deployed and match exported definitions. No action needed.

### Missing Status

Resources marked as `MISSING` are defined in exports but not found in deployment:

**Possible Causes**:
- Resource not deployed by CDK
- Resource deleted manually
- Resource in different region/account
- Resource name mismatch preventing discovery

**Actions**:
1. Check CDK stack deployment logs
2. Verify resource exists in AWS Console
3. Check resource name matches export
4. Verify correct instance/region/account

### Config Diff Status

Resources marked as `CONFIG_DIFF` exist but have configuration differences:

**Possible Causes**:
- Manual changes made after deployment
- CDK configuration doesn't match export
- Environment-specific differences expected

**Actions**:
1. Review differences in report
2. Determine if differences are intentional
3. Update CDK code if differences should be applied
4. Re-export resources if manual changes should be preserved

---

## Report Files

### Connect Validation Report

**Location**: `cleanup/connect_validation_report.json`

**Structure**:
```json
{
  "generated_at": "2025-12-26T11:17:41.855243",
  "summary": {
    "total_instances": 4,
    "total_resources": 127,
    "ok": 73,
    "missing": 16,
    "config_diff": 38
  },
  "instances": [
    {
      "alias": "ocio-aws-test",
      "arn": "arn:aws:connect:...",
      "resources": {
        "ok": [...],
        "missing": [...],
        "errors": [...]
      }
    }
  ]
}
```

### Lambda Validation Report

**Location**: `cleanup/lambdas_validation_report.json`

**Structure**:
```json
{
  "generated_at": "2025-12-26T11:17:41.855243",
  "summary": {
    "total_functions": 15,
    "ok": 12,
    "missing": 2,
    "config_diff": 1
  },
  "functions": {
    "ok": [...],
    "missing": [...],
    "errors": [...]
  }
}
```

### Lex Bots Validation Report

**Location**: `cleanup/lexbots_validation_report.json`

**Structure**:
```json
{
  "generated_at": "2025-12-26T11:17:41.855243",
  "summary": {
    "total_bots": 25,
    "ok": 20,
    "missing": 2,
    "config_diff": 3
  },
  "bots": {
    "ok": [...],
    "missing": [...],
    "errors": [...]
  }
}
```

---

## Best Practices

### 1. Run After Every Deployment

Always run validation scripts after deploying CDK stacks to catch issues early:

```powershell
# After CDK deployment
cdk deploy --all

# Run validations
python cleanup\validate_connect_resources.py --aws-profile ocfo_test
python cleanup\validate_lambdas.py --aws-profile ocfo_test
python cleanup\validate_lexbots.py --aws-profile ocfo_test
```

### 2. Include in CI/CD Pipeline

Add validation scripts to your CI/CD pipeline to automatically validate deployments:

```yaml
# Example GitHub Actions step
- name: Validate Deployment
  run: |
    python cleanup/validate_connect_resources.py --aws-profile ${{ secrets.AWS_PROFILE }}
    python cleanup/validate_lambdas.py --aws-profile ${{ secrets.AWS_PROFILE }}
    python cleanup/validate_lexbots.py --aws-profile ${{ secrets.AWS_PROFILE }}
```

### 3. Review Reports Before Production

Always review validation reports before promoting to production:

1. Check summary statistics
2. Review missing resources
3. Investigate configuration differences
4. Fix issues before production deployment

### 4. Compare Across Environments

Run validations in multiple environments to ensure consistency:

```powershell
# Dev environment
python cleanup\validate_connect_resources.py --aws-profile dev-profile

# Staging environment
python cleanup\validate_connect_resources.py --aws-profile staging-profile

# Compare results
```

### 5. Track Validation History

Save validation reports with timestamps to track changes over time:

```powershell
# Save with timestamp
$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
python cleanup\validate_connect_resources.py --aws-profile ocfo_test
Copy-Item cleanup\connect_validation_report.json "reports\connect_validation_$timestamp.json"
```

---

## Troubleshooting

### Issue: Resources Not Found

**Symptoms**: Many resources marked as `MISSING`

**Solutions**:
1. Verify AWS credentials are correct
2. Check region matches deployment region
3. Verify instance ARNs are correct (for Connect resources)
4. Check resources path is correct
5. Verify resources were exported and copied to `resources/` folder

### Issue: Configuration Differences

**Symptoms**: Many resources marked as `CONFIG_DIFF`

**Solutions**:
1. Review differences in report
2. Check if differences are intentional (environment-specific)
3. Verify CDK code matches export definitions
4. Re-export resources if manual changes were made
5. Update CDK code to match expected configuration

### Issue: Validation Script Fails

**Symptoms**: Script errors or timeouts

**Solutions**:
1. Check AWS CLI is installed and configured
2. Verify AWS credentials have read permissions
3. Check network connectivity
4. Increase timeout values if needed
5. Run with `--aws-profile` if using named profiles

### Issue: Instance Not Found

**Symptoms**: Connect validation can't find instances

**Solutions**:
1. Provide explicit instance ARNs via `--instance-arn`
2. Verify instance aliases match exported names
3. Check instance exists in specified region
4. Verify AWS credentials have Connect read permissions

---

## Integration with CDK Update Process

Validation scripts integrate with the CDK update workflow:

### Workflow Integration

1. **Export Resources**: Run `python export_scripts/main.py`
2. **Copy to Resources**: Move exports to `resources/` folder
3. **Deploy CDK**: Deploy via `cdk deploy` or pipeline
4. **Validate Deployment**: Run validation scripts
5. **Review Results**: Check validation reports
6. **Fix Issues**: Update CDK code if discrepancies found
7. **Re-deploy**: Deploy fixes and validate again

### Using Validation Results

Validation reports help identify:
- Resources that need CDK code updates
- Missing dependencies
- Configuration drift
- Resources that weren't deployed

See [`docs/CDK_UPDATE_GUIDES_INDEX.md`](docs/CDK_UPDATE_GUIDES_INDEX.md) for guides on updating CDK code based on validation results.

---

## Performance Considerations

### Execution Time

Validation scripts use multiprocessing for faster execution:
- **Connect Resources**: ~2-5 minutes for 4 instances with 100+ resources
- **Lambda Functions**: ~30 seconds for 20+ functions
- **Lex Bots**: ~1-2 minutes for 25+ bots

### Optimization Tips

1. **Use Instance ARNs**: Providing instance ARNs speeds up Connect validation
2. **Parallel Execution**: Scripts use ThreadPoolExecutor for parallel API calls
3. **Caching**: Scripts cache deployed resource lists to avoid redundant API calls
4. **Selective Validation**: Run specific validators for resources you're updating

---

## Example Workflow

### Complete Validation Workflow

```powershell
# Step 1: Deploy CDK stacks
cd infra
cdk deploy --all

# Step 2: Validate Connect resources
python ..\cleanup\validate_connect_resources.py `
  --instance-arn "ocio-aws-test=arn:aws:connect:us-east-1:123456789:instance/abc-123" `
  --aws-profile ocfo_test `
  --region us-east-1

# Step 3: Validate Lambda functions
python ..\cleanup\validate_lambdas.py `
  --aws-profile ocfo_test `
  --region us-east-1

# Step 4: Validate Lex bots
python ..\cleanup\validate_lexbots.py `
  --bedrock-kb-arn "KB123456789" `
  --aws-profile ocfo_test `
  --region us-east-1

# Step 5: Review reports
Get-Content cleanup\connect_validation_report.json | ConvertFrom-Json | ConvertTo-Json -Depth 10
Get-Content cleanup\lambdas_validation_report.json | ConvertFrom-Json | ConvertTo-Json -Depth 10
Get-Content cleanup\lexbots_validation_report.json | ConvertFrom-Json | ConvertTo-Json -Depth 10
```

---

## Related Documentation

- [`docs/EXPORT_PROCESS_DOCUMENTATION.md`](docs/EXPORT_PROCESS_DOCUMENTATION.md) - Export process that generates resources for validation
- [`docs/CDK_UPDATE_GUIDES_INDEX.md`](docs/CDK_UPDATE_GUIDES_INDEX.md) - Guides for updating CDK code based on validation results
- [`docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`](docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md) - Updating Connect resources
- [`docs/CDK_UPDATE_GUIDE_LAMBDAS.md`](docs/CDK_UPDATE_GUIDE_LAMBDAS.md) - Updating Lambda functions
- [`docs/CDK_UPDATE_GUIDE_LEX_BOTS.md`](docs/CDK_UPDATE_GUIDE_LEX_BOTS.md) - Updating Lex bots

---

## Summary

Validation scripts provide essential post-deployment verification:

- **Verify Deployment**: Ensure all resources are deployed correctly
- **Identify Issues**: Find missing resources and configuration differences
- **Maintain Consistency**: Keep deployed resources aligned with exports
- **Support Troubleshooting**: Help diagnose deployment problems

Run validation scripts regularly as part of your deployment workflow to maintain infrastructure consistency and catch issues early.

