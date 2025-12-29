# Cleanup Scripts

This directory contains validation scripts for verifying that deployed AWS resources match local resource definitions. These scripts help ensure consistency between exported resources and actual AWS deployments.

## Overview

These scripts help with:
- **Validation**: Comparing deployed resources against local definitions
- **Verification**: Ensuring resources are correctly deployed
- **Reporting**: Generating detailed validation reports
- **Debugging**: Identifying discrepancies between expected and actual state

---

## Scripts

### 1. `validate_connect_resources.py`

**Purpose**: Validates deployed AWS Connect resources against local resource definitions.

**What it does**:
- Compares deployed Connect resources with exported definitions
- Validates:
  - Contact flows (content, state, dependencies)
  - Contact flow modules (content, state, dependencies)
  - Queues (configuration, hours of operation, routing profiles)
  - Hours of operations (schedules, time zones)
  - Routing profiles (queue associations, default queues)
  - Prompts (content, audio files)
- Uses multiprocessing for faster execution
- Generates detailed validation reports
- Identifies missing resources, configuration differences, and dependency issues

**How to run**:
```powershell
# Basic usage (discovers instances by alias)
python validate_connect_resources.py

# With instance ARN mapping
python validate_connect_resources.py --instance-arn "ocio-aws-test=arn:aws:connect:us-east-1:123456789:instance/abc-123"

# Multiple instances
python validate_connect_resources.py --instance-arn "ocio-aws-test=arn:...,oft-aws-test=arn:..."

# With custom profile and region
python validate_connect_resources.py --aws-profile my-profile --region us-west-2

# Custom resources path
python validate_connect_resources.py --resources-path ./my-resources
```

**Parameters**:
- `--instance-arn` (string, optional): Instance ARN mapping in format `alias1=arn1,alias2=arn2` (e.g., `'ocio-aws-test=arn:aws:connect:us-east-1:123456789:instance/abc-123'`). If omitted, script will try to discover instances by alias.
- `--region` (string, optional): AWS region (default: `us-east-1`)
- `--aws-profile` (string, optional): AWS profile to use for CLI commands
- `--account-id` (string, optional): AWS account ID (for validation/display purposes)
- `--resources-path` (string, optional): Path to resources directory (default: `../resources`)

**Inputs**:
- Local resource definitions in `resources/connect/instances/{instance_alias}/`:
  - `flows/`: Contact flow JSON files
  - `modules/`: Contact flow module JSON files
  - `queues/`: Queue JSON files
  - `hours/`: Hours of operation JSON files
  - `prompts/`: Prompt JSON files
  - `routing_profiles/`: Routing profile JSON files
- AWS Connect instances accessible via AWS CLI

**Outputs**:
- Console output with validation results
- `connect_validation_report.json`: Detailed JSON validation report containing:
  - Per-instance validation results
  - Resource-by-resource comparison
  - Status indicators (OK, MISSING, NAME_CHANGED, CONFIG_DIFF)
  - Detailed differences for mismatched resources
  - Summary statistics

**How it helps**:
- Ensures deployed resources match exported definitions
- Identifies configuration drift
- Validates deployment correctness
- Supports CI/CD validation pipelines
- Helps debug deployment issues

**Example Output**:
```
Validating Connect Resources
============================
Instance: ocio-aws-test
  ✓ Flow: OCIO-Main-Flow (OK)
  ✗ Flow: OCIO-Support-Flow (CONFIG_DIFF)
    - Deployed timeout: 30s, Expected: 60s
  ⊘ Queue: OCIO-Support-Queue (MISSING)
```

---

### 2. `validate_lambdas.py`

**Purpose**: Validates deployed AWS Lambda functions against local resource definitions.

**What it does**:
- Compares deployed Lambda functions with exported definitions
- Validates:
  - Function existence
  - Function name
  - Runtime (Python version, Node.js version, etc.)
  - Handler function
  - Timeout configuration
  - Memory allocation
  - Environment variables (presence, values)
  - IAM role associations
  - VPC configuration
  - Dead letter queue configuration
- Uses multiprocessing for faster execution
- Generates detailed validation reports
- Identifies missing functions, configuration mismatches, and missing environment variables

**How to run**:
```powershell
# Basic usage
python validate_lambdas.py

# With custom profile and region
python validate_lambdas.py --aws-profile my-profile --region us-west-2

# Custom resources path
python validate_lambdas.py --resources-path ./my-resources

# With account ID for display
python validate_lambdas.py --account-id 123456789012
```

**Parameters**:
- `--region` (string, optional): AWS region (default: `us-east-1`)
- `--aws-profile` (string, optional): AWS profile to use for CLI commands
- `--account-id` (string, optional): AWS account ID (for validation/display purposes)
- `--resources-path` (string, optional): Path to resources directory (default: `../resources`)

**Inputs**:
- Local Lambda definitions in `resources/lambdas/{function_name}/`:
  - `function.json`: Function configuration
  - `get_function.json`: Detailed function information
- AWS Lambda functions accessible via AWS CLI

**Outputs**:
- Console output with validation results
- Validation report JSON containing:
  - Per-function validation results
  - Status indicators (OK, MISSING, NAME_CHANGED, CONFIG_DIFF, ENV_MISSING)
  - Configuration differences
  - Missing environment variables
  - Environment variable mismatches
  - Summary statistics

**How it helps**:
- Ensures deployed Lambda functions match exported definitions
- Validates environment variable configuration
- Identifies runtime and handler mismatches
- Supports CI/CD validation pipelines
- Helps debug Lambda deployment issues

**Example Output**:
```
Validating Lambda Functions
===========================
✓ my-function-handler (OK)
✗ my-support-function (CONFIG_DIFF)
  - Runtime: Deployed=python3.9, Expected=python3.11
  - Timeout: Deployed=30s, Expected=60s
⊘ my-missing-function (MISSING)
⚠ my-function-with-env (ENV_MISSING)
  - Missing env vars: DATABASE_URL, API_KEY
```

---

### 3. `validate_lexbots.py`

**Purpose**: Validates deployed AWS Lex V2 bots against local resource definitions.

**What it does**:
- Compares deployed Lex V2 bots with exported definitions
- Validates:
  - Bot existence and configuration
  - Bot aliases and versions
  - Intents (presence, configuration)
  - Slots (presence, configuration, types)
  - Utterances (presence, variations)
  - Bedrock Knowledge Base references
  - Lambda code hook associations
  - IAM role associations
- Uses multiprocessing for faster execution
- Generates detailed validation reports
- Identifies missing bots, intent/slot mismatches, and KB reference issues

**How to run**:
```powershell
# Basic usage
python validate_lexbots.py

# With custom profile and region
python validate_lexbots.py --aws-profile my-profile --region us-west-2

# Custom resources path
python validate_lexbots.py --resources-path ./my-resources

# With Bedrock KB ARNs for validation
python validate_lexbots.py --bedrock-kb-arns "arn:aws:bedrock:us-east-1:123456789:knowledge-base/ABC123"

# Multiple KB ARNs
python validate_lexbots.py --bedrock-kb-arns "arn1,arn2,arn3"

# With account ID
python validate_lexbots.py --account-id 123456789012
```

**Parameters**:
- `--region` (string, optional): AWS region (default: `us-east-1`)
- `--aws-profile` (string, optional): AWS profile to use for CLI commands
- `--account-id` (string, optional): AWS account ID (for validation/display purposes)
- `--resources-path` (string, optional): Path to resources directory (default: `../resources`)
- `--bedrock-kb-arns` (string, optional): Comma-separated list of Bedrock Knowledge Base ARNs/IDs for validation. If provided, validates that KB references in bots point to valid KBs.

**Inputs**:
- Local Lex bot definitions in `resources/lexbots/{bot_name}/`:
  - `bot.json`: Bot definition
  - `intents/`: Intent definitions
  - `slots/`: Slot definitions
  - `aliases/`: Bot alias configurations
- AWS Lex V2 bots accessible via AWS CLI
- (Optional) Bedrock Knowledge Base ARNs for reference validation

**Outputs**:
- Console output with validation results
- Validation report JSON containing:
  - Per-bot validation results
  - Status indicators (OK, MISSING, NAME_CHANGED, CONFIG_DIFF)
  - Bot configuration differences
  - Intent validation results (OK, MISSING, SLOT_MISSING, UTTERANCE_DIFF, KB_MISSING)
  - Slot validation results
  - Missing utterances
  - Bedrock KB reference issues
  - Summary statistics

**How it helps**:
- Ensures deployed Lex bots match exported definitions
- Validates intent and slot configurations
- Verifies Bedrock Knowledge Base references
- Identifies missing or mismatched utterances
- Supports CI/CD validation pipelines
- Helps debug Lex bot deployment issues

**Example Output**:
```
Validating Lex Bots
===================
Bot: MySupportBot
  ✓ Intent: GetSupport (OK)
  ✗ Intent: BookAppointment (SLOT_MISSING)
    - Missing slot: AppointmentDate
  ⚠ Intent: CheckStatus (KB_MISSING)
    - KB reference points to non-existent KB: arn:aws:bedrock:.../INVALID
  ⊘ Intent: CancelOrder (MISSING)
```

---

## Common Workflows

### Validate All Resources

```powershell
# Validate Connect resources
python validate_connect_resources.py --instance-arn "ocio-aws-test=arn:aws:connect:us-east-1:123456789:instance/abc-123"

# Validate Lambda functions
python validate_lambdas.py

# Validate Lex bots
python validate_lexbots.py --bedrock-kb-arns "arn:aws:bedrock:us-east-1:123456789:knowledge-base/ABC123"
```

### CI/CD Integration

```powershell
# Run validation and exit with error code on failure
python validate_connect_resources.py --instance-arn "..." || exit 1
python validate_lambdas.py || exit 1
python validate_lexbots.py || exit 1
```

### Custom Resources Path

```powershell
# Validate against custom resources directory
python validate_connect_resources.py --resources-path ./custom-resources
python validate_lambdas.py --resources-path ./custom-resources
python validate_lexbots.py --resources-path ./custom-resources
```

### Multi-Region Validation

```powershell
# Validate resources in different regions
python validate_connect_resources.py --region us-east-1 --instance-arn "..."
python validate_connect_resources.py --region us-west-2 --instance-arn "..."
```

---

## Validation Report Format

All validation scripts generate JSON reports with the following structure:

```json
{
  "timestamp": "2024-01-15T10:30:00Z",
  "region": "us-east-1",
  "account_id": "123456789012",
  "summary": {
    "total_resources": 100,
    "ok": 85,
    "missing": 5,
    "config_diff": 8,
    "name_changed": 2
  },
  "results": [
    {
      "resource_type": "contact_flow",
      "resource_name": "MyFlow",
      "status": "OK",
      "local_config": {...},
      "deployed_config": {...},
      "differences": []
    },
    {
      "resource_type": "contact_flow",
      "resource_name": "MyOtherFlow",
      "status": "CONFIG_DIFF",
      "differences": [
        "Timeout: Deployed=30s, Expected=60s",
        "Memory: Deployed=128MB, Expected=256MB"
      ]
    }
  ]
}
```

---

## Status Indicators

- **OK**: Resource matches expected configuration
- **MISSING**: Resource not found in AWS (exists in local definitions)
- **NAME_CHANGED**: Resource exists but name differs
- **CONFIG_DIFF**: Resource exists but configuration differs
- **ENV_MISSING**: Lambda function missing required environment variables (Lambda validation only)
- **SLOT_MISSING**: Intent missing required slots (Lex validation only)
- **UTTERANCE_DIFF**: Intent utterances differ (Lex validation only)
- **KB_MISSING**: Bedrock Knowledge Base reference invalid (Lex validation only)

---

## Requirements

- **Python 3.x**: Required for all scripts
- **AWS CLI**: Required for AWS API calls
- **boto3**: Python AWS SDK (if used directly)
- **AWS Credentials**: Configured via profiles or environment variables
- **Local Resource Definitions**: Exported resources in `resources/` directory structure

---

## Notes

- All scripts use AWS CLI for API calls (not boto3 directly)
- Multiprocessing is used for faster execution on large resource sets
- Validation reports are saved as JSON files for programmatic processing
- Scripts exit with non-zero code on validation failures (useful for CI/CD)
- Instance ARN mappings can be provided via command line or discovered automatically
- Bedrock KB validation is optional - provide `--bedrock-kb-arns` to enable
- Resources path defaults to `../resources` relative to script directory
- Region defaults to `us-east-1` if not specified

---

## Troubleshooting

### Instance Not Found

If Connect instance validation fails with "instance not found":
- Verify instance ARN is correct
- Check AWS profile has access to the instance
- Ensure region matches instance region
- Try providing instance ARN explicitly with `--instance-arn`

### Lambda Function Not Found

If Lambda validation fails:
- Verify function names match exactly (case-sensitive)
- Check AWS profile has Lambda read permissions
- Ensure region matches function region
- Verify function exists in the account

### Lex Bot Not Found

If Lex bot validation fails:
- Verify bot names match exactly (case-sensitive)
- Check AWS profile has Lex read permissions
- Ensure region matches bot region
- Verify bot exists and is accessible

### Permission Errors

If you encounter permission errors:
- Verify AWS profile has required read permissions
- Check IAM policies for Connect, Lambda, Lex read access
- Ensure profile is correctly configured: `aws configure --profile my-profile`

### Slow Validation

If validation is slow:
- Scripts use multiprocessing by default
- Large resource sets may take several minutes
- Consider validating specific resources or instances
- Check network connectivity to AWS

---

## Integration with CI/CD

These validation scripts can be integrated into CI/CD pipelines:

```yaml
# Example GitHub Actions workflow
- name: Validate Connect Resources
  run: |
    python cleanup/validate_connect_resources.py \
      --instance-arn "${{ secrets.CONNECT_INSTANCE_ARN }}" \
      --aws-profile ${{ secrets.AWS_PROFILE }} \
      --region us-east-1
```

```powershell
# Example Azure DevOps pipeline
python cleanup/validate_lambdas.py --aws-profile $(AWS_PROFILE) --region $(AWS_REGION)
if ($LASTEXITCODE -ne 0) {
    Write-Error "Lambda validation failed"
    exit 1
}
```

