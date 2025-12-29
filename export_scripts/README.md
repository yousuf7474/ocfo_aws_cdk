# Export Scripts

This directory contains scripts for exporting AWS Connect resources, Lex bots, Lambda functions, DynamoDB tables, Bedrock Knowledge Bases, and other AWS resources into CDK-compatible formats.

## Overview

These scripts help with:
- **Exporting**: Extracting AWS resources into JSON files for version control and CDK deployment
- **Mapping**: Building dependency mappings between resources (flows, modules, Lex bots, Lambdas, etc.)
- **Transformation**: Converting ARNs to SSM parameter references for environment portability
- **Deployment**: Deploying exported resources back to AWS

---

## Main Orchestration Script

### `main.py`

**Purpose**: Orchestrates the complete export and ARN replacement pipeline.

**What it does**:
1. Exports Lex bots (latest version)
2. Exports Connect resources (CDK format)
3. Builds Lex bot IAM mapping
4. Builds Lex bot code-hook → Lambda mapping
5. Exports Lambda functions (config + code)
6. Generates per-Lambda requirements.txt files
7. Exports DynamoDB tables
8. Exports Bedrock Knowledge Bases
9. Exports VPC configurations
10. Exports Amazon Q in Connect (QIC) configurations
11. Builds flow/module/Lex/KB mapping JSON
12. Generates ARN → SSM parameter mappings
13. Replaces ARNs with SSM dynamic references in copied exports
14. Cleans up unused Lambda functions
15. Validates IAM exports

**How to run**:
```powershell
# Basic usage with defaults
python main.py

# With custom profile and region
python main.py --profile my-profile --region us-west-2

# With specific Lex version
python main.py --lex-version 1

# Dry run for ARN replacements
python main.py --dry-run-replacements

# Custom SSM version label
python main.py --ssm-version v1.0
```

**Parameters**:
- `--profile` (string, optional): AWS profile for all export scripts (default: `ocfo_test`)
- `--region` (string, optional): AWS region for all export scripts (default: `us-east-1`)
- `--lex-version` (string, optional): Explicit Lex bot version to export (e.g., `1` or `DRAFT`). If omitted, version 1 is preferred, then DRAFT, then highest available.
- `--ssm-version` (string, optional): Version/label to use in SSM dynamic refs (default: `latest`)
- `--dry-run-replacements` (flag): Run ARN replacements in dry-run mode against copied exports

**Inputs**:
- AWS credentials configured
- Access to AWS Connect, Lex, Lambda, DynamoDB, Bedrock, VPC services

**Outputs**:
- `resources/connect/`: Exported Connect resources
- `resources/lexbots/`: Exported Lex bots
- `resources/lambdas/`: Exported Lambda functions
- `resources/iam/`: Exported IAM roles and policies
- `dynamodb_exports/`: Exported DynamoDB tables
- `flow_modules_queues_hoo_prompts_exports/`: Flow/module exports
- `flow_modules_queues_hoo_prompts_exports_replaced/`: Exports with SSM references
- `output/flow_module_lex_bedrock_mappings.json`: Resource dependency mappings
- `output/arn_ssm_mappings.json`: ARN to SSM parameter mappings
- `output/lex_code_hook_mappings.json`: Lex bot code hook mappings

**How it helps**:
- Automates the entire export pipeline
- Ensures correct execution order
- Handles dependencies between resources
- Produces CDK-ready exports

---

## Export Scripts

### 1. `export_connect_resources_cdk.py`

**Purpose**: Exports Amazon Connect resources in CDK-compatible format.

**What it does**:
- Exports hours of operations, prompts, queues, routing profiles, modules, and flows
- Uses logical names (not IDs) for filenames
- Replaces IDs/ARNs with placeholder references
- Creates manifest.json with deploy order
- Tracks dependencies for validation
- Validates Connect flow rules

**How to run**:
```powershell
# Basic usage
python export_connect_resources_cdk.py

# With custom profile and region
python export_connect_resources_cdk.py --profile my-profile --region us-west-2

# Specific instance only
python export_connect_resources_cdk.py --instance-id abc-123-def-456

# Custom output directory
python export_connect_resources_cdk.py --output-dir ./my-exports

# Custom Lex directory for bot name mapping
python export_connect_resources_cdk.py --lex-dir ./lex-exports
```

**Parameters**:
- `--profile` (string, optional): AWS profile to use (default: `ocfo_test`)
- `--region` (string, optional): AWS region to use (default: `us-east-1`)
- `--output-dir` (string, optional): Output directory for exports (default: `<script_dir>/resources/connect`)
- `--lex-dir` (string, optional): Directory containing Lex bot exports for bot name mapping (default: `<script_dir>/resources/lexbots`)
- `--lex-mappings` (string, optional): Path to lex_code_hook_mappings.json file (default: `<script_dir>/output/lex_code_hook_mappings.json`)
- `--instance-id` (string, optional): Specific Connect instance ID to export (if omitted, exports from all instances)

**Inputs**:
- AWS Connect instances accessible via profile
- Lex bot exports (optional, for better mapping)

**Outputs**:
- `resources/connect/instances/{instance_alias}/`: Per-instance exports
  - `flows/`: Contact flow JSON files
  - `modules/`: Contact flow module JSON files
  - `queues/`: Queue JSON files
  - `hours/`: Hours of operation JSON files
  - `prompts/`: Prompt JSON files
  - `routing_profiles/`: Routing profile JSON files
  - `inventory.json`: Resource inventory
  - `manifest.json`: Deployment order manifest

**How it helps**:
- Creates CDK-compatible resource definitions
- Enables infrastructure as code for Connect resources
- Supports multi-environment deployments

---

### 2. `export_lex_bots_latest.py`

**Purpose**: Exports Lex V2 bots using AWS CLI v2.

**What it does**:
- Lists all Lex V2 bots in the account
- Exports bot definitions, intents, slots, and utterances
- Prefers version 1, then DRAFT, then highest available version
- Exports bot aliases and locale configurations
- Includes Lambda code hook mappings

**How to run**:
```powershell
# Basic usage
python export_lex_bots_latest.py

# With custom profile and region
python export_lex_bots_latest.py --profile my-profile --region us-west-2

# Specific Lex version
python export_lex_bots_latest.py --lex-version 1

# Custom output directory
python export_lex_bots_latest.py --output-dir ./lex-exports
```

**Parameters**:
- `--profile` (string, optional): AWS profile to use (default: `ocfo_test`)
- `--region` (string, optional): AWS region (default: `us-east-1`)
- `--lex-version` (string, optional): Explicit Lex bot version to export (e.g., `1` or `DRAFT`)
- `--output-dir` (string, optional): Output directory (default: `<script_dir>/resources/lexbots`)

**Inputs**:
- AWS Lex V2 bots accessible via profile
- AWS CLI v2 installed

**Outputs**:
- `resources/lexbots/{bot_name}/`: Per-bot exports
  - `bot.json`: Bot definition
  - `intents/`: Intent definitions
  - `slots/`: Slot definitions
  - `aliases/`: Bot alias configurations

**How it helps**:
- Exports Lex bots for version control
- Enables CDK-based Lex bot deployment
- Preserves bot configurations across environments

---

### 3. `export_lambdas.py`

**Purpose**: Exports AWS Lambda functions (configuration + code).

**What it does**:
- Lists all Lambda functions in the account/region
- Exports function configuration (runtime, handler, timeout, memory, env vars, etc.)
- Downloads function code as ZIP files
- Exports IAM roles and policies used by functions
- Optionally filters to only functions used in Connect/Lex

**How to run**:
```powershell
# Basic usage
python export_lambdas.py

# With custom profile and region
python export_lambdas.py --profile my-profile --region us-west-2

# Only export Lambdas used in Connect/Lex
python export_lambdas.py --filter-unused
```

**Parameters**:
- `--profile` (string, optional): AWS shared credentials profile name (default: `ocfo_test`)
- `--region` (string, optional): AWS region (default: `us-east-1`)
- `--filter-unused` (flag): Only export Lambda functions used in Connect flows or Lex bots (requires mappings files)

**Inputs**:
- AWS Lambda functions accessible via profile
- (Optional) `output/flow_module_lex_bedrock_mappings.json` for filtering

**Outputs**:
- `resources/lambdas/{function_name}/`: Per-function exports
  - `function.json`: Function configuration
  - `get_function.json`: Detailed function info
  - `code.zip`: Function code package
  - `requirements.txt`: Python dependencies (if applicable)

**How it helps**:
- Exports Lambda functions for version control
- Enables CDK-based Lambda deployment
- Preserves function code and configuration

---

### 4. `export_dynamodb_tables.py`

**Purpose**: Exports DynamoDB table definitions and data.

**What it does**:
- Lists DynamoDB tables
- Exports table schemas (keys, indexes, attributes)
- Exports table data as JSON
- Handles pagination for large tables

**How to run**:
```powershell
# Basic usage
python export_dynamodb_tables.py

# With custom profile, region, and output directory
python export_dynamodb_tables.py --profile my-profile --region us-west-2 --output-dir ./ddb-exports
```

**Parameters**:
- `--profile` (string, optional): AWS profile to use (default: `ocfo_test`)
- `--region` (string, optional): AWS region (default: `us-east-1`)
- `--output-dir` (string, optional): Output directory (default: `<script_dir>/dynamodb_exports`)

**Inputs**:
- DynamoDB tables accessible via profile

**Outputs**:
- `dynamodb_exports/{table_name}.json`: Table schema and data

**How it helps**:
- Exports DynamoDB tables for backup and migration
- Enables CDK-based table creation
- Preserves table structure and data

---

### 5. `export_bedrock_kb.py`

**Purpose**: Exports Bedrock Knowledge Base configurations.

**What it does**:
- Lists Bedrock Knowledge Bases
- Exports KB configuration (data source, embeddings model, etc.)
- Exports associated IAM roles and policies
- Exports S3 data source configurations

**How to run**:
```powershell
# Basic usage
python export_bedrock_kb.py

# With custom profile and region
python export_bedrock_kb.py --profile my-profile --region us-west-2
```

**Parameters**:
- `--profile` (string, optional): AWS profile to use (default: `ocfo_test`)
- `--region` (string, optional): AWS region (default: `us-east-1`)

**Inputs**:
- Bedrock Knowledge Bases accessible via profile

**Outputs**:
- `resources/bedrock_kb/{kb_id}.json`: KB configuration

**How it helps**:
- Exports Bedrock KBs for version control
- Enables CDK-based KB deployment
- Preserves KB configurations

---

### 6. `export_vpc_configs.py`

**Purpose**: Exports VPC configurations used by Connect resources.

**What it does**:
- Exports VPC, subnet, and security group configurations
- Maps VPC resources to Connect instances
- Exports network ACLs and route tables

**How to run**:
```powershell
# Basic usage
python export_vpc_configs.py

# With custom profile and region
python export_vpc_configs.py --profile my-profile --region us-west-2
```

**Parameters**:
- `--profile` (string, optional): AWS profile to use (default: `ocfo_test`)
- `--region` (string, optional): AWS region (default: `us-east-1`)

**Inputs**:
- VPC resources accessible via profile

**Outputs**:
- `resources/vpc_configs/`: VPC configuration exports

**How it helps**:
- Documents network configurations
- Enables network infrastructure as code

---

### 7. `export_qic.py`

**Purpose**: Exports Amazon Q in Connect (QIC) configurations.

**What it does**:
- Exports QIC instance configurations
- Exports data source configurations
- Exports integration settings

**How to run**:
```powershell
# Basic usage
python export_qic.py

# With custom profile and region
python export_qic.py --profile my-profile --region us-west-2
```

**Parameters**:
- `--profile` (string, optional): AWS profile to use (default: `ocfo_test`)
- `--region` (string, optional): AWS region (default: `us-east-1`)

**Inputs**:
- QIC instances accessible via profile

**Outputs**:
- `resources/qic/`: QIC configuration exports

**How it helps**:
- Exports QIC configurations for version control
- Enables CDK-based QIC deployment

---

## Mapping Scripts

### 8. `build_flow_module_mappings.py`

**Purpose**: Builds comprehensive mappings between flows, modules, Lex bots, Bedrock KBs, and Lambdas.

**What it does**:
- Analyzes Connect flows and modules for dependencies
- Maps Lex bot references
- Maps Bedrock Knowledge Base references
- Maps Lambda function references
- Creates dependency graph JSON

**How to run**:
```powershell
# Basic usage
python build_flow_module_mappings.py

# With custom parameters
python build_flow_module_mappings.py --profile my-profile --region us-west-2 --flows-dir ./flows --lex-dir ./lex --output ./mappings.json
```

**Parameters**:
- `--profile` (string, optional): AWS profile to use (default: `ocfo_test`)
- `--region` (string, optional): AWS region (default: `us-east-1`)
- `--flows-dir` (string, optional): Directory containing Connect exports (default: `<script_dir>/resources/connect`)
- `--lex-dir` (string, optional): Directory containing Lex bot exports (default: `<script_dir>/resources/lexbots`)
- `--dynamodb-dir` (string, optional): Directory containing DynamoDB exports (default: `<script_dir>/dynamodb_exports`)
- `--output` (string, optional): Output JSON file path (default: `<script_dir>/output/flow_module_lex_bedrock_mappings.json`)
- `--account-id` (string, optional): AWS account ID for ARN validation

**Inputs**:
- Connect resource exports
- Lex bot exports
- DynamoDB exports (optional)

**Outputs**:
- `output/flow_module_lex_bedrock_mappings.json`: Dependency mappings

**How it helps**:
- Documents resource dependencies
- Enables dependency validation
- Supports deployment ordering

---

### 9. `build_lexbot_codehook_mappings.py`

**Purpose**: Builds mappings between Lex bots and Lambda functions used in code hooks.

**What it does**:
- Analyzes Lex bot exports for Lambda code hook references
- Maps bot → alias → locale → Lambda ARN relationships
- Creates reverse mapping (Lambda → bots)

**How to run**:
```powershell
# Basic usage
python build_lexbot_codehook_mappings.py

# With custom parameters
python build_lexbot_codehook_mappings.py --profile my-profile --region us-west-2 --lex-dir ./lex --output ./hooks.json
```

**Parameters**:
- `--profile` (string, optional): AWS profile to use (default: `ocfo_test`)
- `--region` (string, optional): AWS region (default: `us-east-1`)
- `--lex-dir` (string, optional): Directory containing Lex bot exports (default: `<script_dir>/resources/lexbots`)
- `--output` (string, optional): Output JSON file path (default: `<script_dir>/output/lex_code_hook_mappings.json`)

**Inputs**:
- Lex bot exports

**Outputs**:
- `output/lex_code_hook_mappings.json`: Code hook mappings

**How it helps**:
- Documents Lambda usage in Lex bots
- Enables Lambda dependency analysis
- Supports Lambda cleanup (identifying unused functions)

---

### 10. `build_lexbot_iam_mapping.py`

**Purpose**: Builds IAM role and policy mappings for Lex bots.

**What it does**:
- Analyzes Lex bot exports for IAM role references
- Maps bot → IAM role relationships
- Exports IAM role configurations

**How to run**:
```powershell
# Basic usage
python build_lexbot_iam_mapping.py

# With custom profile and region
python build_lexbot_iam_mapping.py --profile my-profile --region us-west-2
```

**Parameters**:
- `--profile` (string, optional): AWS profile to use (default: `ocfo_test`)
- `--region` (string, optional): AWS region (default: `us-east-1`)

**Inputs**:
- Lex bot exports

**Outputs**:
- `resources/iam/`: IAM role and policy exports

**How it helps**:
- Documents IAM requirements for Lex bots
- Enables IAM infrastructure as code

---

### 11. `generate_ssm_arn_mappings.py`

**Purpose**: Generates mappings from ARNs to SSM parameter paths.

**What it does**:
- Analyzes resource exports for ARN references
- Creates SSM parameter path mappings for each ARN
- Generates mapping JSON for ARN replacement

**How to run**:
```powershell
# Basic usage
python generate_ssm_arn_mappings.py

# With custom parameters
python generate_ssm_arn_mappings.py --profile my-profile --region us-west-2 --input ./mappings.json --output ./arn_mappings.json
```

**Parameters**:
- `--profile` (string, optional): AWS profile to use (default: `ocfo_test`)
- `--region` (string, optional): AWS region (default: `us-east-1`)
- `--input` (string, optional): Input flow/module mappings JSON (default: `<script_dir>/output/flow_module_lex_bedrock_mappings.json`)
- `--output` (string, optional): Output ARN mapping JSON (default: `<script_dir>/output/arn_ssm_mappings.json`)
- `--connect-dir` (string, optional): Directory containing Connect exports (default: `<script_dir>/resources/connect`)

**Inputs**:
- Flow/module mappings JSON
- Connect resource exports

**Outputs**:
- `output/arn_ssm_mappings.json`: ARN to SSM parameter mappings

**How it helps**:
- Enables environment portability (dev/staging/prod)
- Supports SSM-based resource references
- Reduces hardcoded ARNs in exports

---

### 12. `replace_arns_with_ssm.py`

**Purpose**: Replaces ARNs with SSM dynamic references in exported resources.

**What it does**:
- Reads ARN to SSM mappings
- Replaces ARN references in flow/module JSON files
- Uses SSM dynamic reference format: `{{resolve:ssm:parameter-path:version}}`
- Creates replaced copies of exports

**How to run**:
```powershell
# Basic usage
python replace_arns_with_ssm.py --root ./exports --mapping ./arn_mappings.json --version latest

# Dry run (preview changes)
python replace_arns_with_ssm.py --root ./exports --mapping ./arn_mappings.json --version latest --dry-run

# Custom SSM version label
python replace_arns_with_ssm.py --root ./exports --mapping ./arn_mappings.json --version v1.0
```

**Parameters**:
- `--root` (string, required): Root directory containing exports to process
- `--mapping` (string, required): Path to ARN to SSM mappings JSON file
- `--version` (string, required): SSM parameter version/label to use (e.g., `latest`, `v1.0`)
- `--dry-run` (flag): Preview changes without modifying files

**Inputs**:
- Export directory tree
- ARN to SSM mappings JSON

**Outputs**:
- Modified JSON files with SSM references instead of ARNs

**How it helps**:
- Makes exports environment-agnostic
- Enables multi-environment deployments
- Reduces manual ARN updates

---

## Utility Scripts

### 13. `generate_lambda_requirements.py`

**Purpose**: Generates requirements.txt files for Lambda functions.

**What it does**:
- Analyzes Lambda function code
- Extracts Python import statements
- Generates requirements.txt files
- Handles different Python versions

**How to run**:
```powershell
# Basic usage
python generate_lambda_requirements.py

# With custom profile and region
python generate_lambda_requirements.py --profile my-profile --region us-west-2
```

**Parameters**:
- `--profile` (string, optional): AWS profile to use (default: `ocfo_test`)
- `--region` (string, optional): AWS region (default: `us-east-1`)

**Inputs**:
- Lambda function exports

**Outputs**:
- `requirements.txt` files in Lambda function directories

**How it helps**:
- Documents Lambda dependencies
- Enables reproducible Lambda deployments
- Supports dependency management

---

### 14. `sanitize_exports.py`

**Purpose**: Sanitizes Connect export JSON files.

**What it does**:
- Removes sensitive information
- Normalizes JSON formatting
- Validates JSON structure
- Removes temporary fields

**How to run**:
```powershell
# Basic usage
python sanitize_exports.py --input-dir ./exports --output-dir ./sanitized

# Dry run (preview changes)
python sanitize_exports.py --input-dir ./exports --output-dir ./sanitized --dry-run
```

**Parameters**:
- `--input-dir` (string, required): Input directory containing exports
- `--output-dir` (string, required): Output directory for sanitized exports
- `--dry-run` (flag): Preview changes without modifying files

**Inputs**:
- Export JSON files

**Outputs**:
- Sanitized JSON files

**How it helps**:
- Removes sensitive data before committing to version control
- Normalizes exports for consistency
- Validates export integrity

---

### 15. `update_export_arns.py`

**Purpose**: Rewrites AWS ARN region/account IDs in exports.

**What it does**:
- Updates ARN account IDs and regions
- Useful for porting exports to different accounts/regions
- Preserves resource structure

**How to run**:
```powershell
# Basic usage
python update_export_arns.py us-west-2 123456789012

# With custom directories
python update_export_arns.py us-west-2 123456789012 --input-dir ./exports --output-dir ./updated
```

**Parameters**:
- `region` (positional, required): Target AWS region (e.g., `us-east-1`)
- `account_id` (positional, required): Target 12-digit AWS account ID
- `--input-dir` (string, optional): Input directory (default: current directory)
- `--output-dir` (string, optional): Output directory (default: overwrites input)
- `--dry-run` (flag): Preview changes without modifying files

**Inputs**:
- Export files containing ARNs

**Outputs**:
- Updated export files with new ARNs

**How it helps**:
- Ports exports to different AWS accounts/regions
- Updates ARNs for environment migration

---

### 16. `validate_iam_exports.py`

**Purpose**: Validates IAM role and policy exports.

**What it does**:
- Validates IAM role JSON structure
- Checks policy document syntax
- Verifies role trust relationships
- Reports validation errors

**How to run**:
```powershell
# Basic usage
python validate_iam_exports.py

# With custom profile and region
python validate_iam_exports.py --profile my-profile --region us-west-2
```

**Parameters**:
- `--profile` (string, optional): AWS profile to use (default: `ocfo_test`)
- `--region` (string, optional): AWS region (default: `us-east-1`)

**Inputs**:
- IAM role and policy exports

**Outputs**:
- Validation report

**How it helps**:
- Ensures IAM exports are valid
- Prevents deployment errors
- Validates policy syntax

---

## Deployment Scripts

### 17. `deploy_lex_bots.py`

**Purpose**: Deploys Lex bots with updated configurations.

**What it does**:
- Reads Lex bot exports
- Creates/updates Lex bots
- Creates/updates intents and slots
- Creates/updates bot aliases
- Handles versioning

**How to run**:
```powershell
# Basic usage
python deploy_lex_bots.py

# Dry run (preview changes)
python deploy_lex_bots.py --dry-run

# Specific bot only
python deploy_lex_bots.py --bot-name MyBot

# With custom profile and region
python deploy_lex_bots.py --profile my-profile --region us-west-2
```

**Parameters**:
- `--profile` (string, optional): AWS profile to use (default: from script)
- `--region` (string, optional): AWS region (default: from script)
- `--account-id` (string, optional): AWS account ID (default: from script)
- `--bot-name` (string, optional): Deploy specific bot only
- `--dry-run` (flag): Show what would be done without deploying

**Inputs**:
- Lex bot exports in `resources/lexbots/`

**Outputs**:
- Deployed/updated Lex bots in AWS

**How it helps**:
- Automates Lex bot deployment
- Enables infrastructure as code for Lex
- Supports version-controlled bot deployments

---

### 18. `deploy_bedrock_kb.py`

**Purpose**: Deploys Bedrock Knowledge Bases.

**What it does**:
- Creates/updates Bedrock Knowledge Bases
- Configures data sources
- Sets up IAM roles and policies
- Configures S3 integrations

**How to run**:
```powershell
# Basic usage
python deploy_bedrock_kb.py

# Dry run (preview changes)
python deploy_bedrock_kb.py --dry-run

# With custom parameters
python deploy_bedrock_kb.py --profile my-profile --region us-west-2
```

**Parameters**:
- `--profile` (string, optional): AWS profile to use
- `--region` (string, optional): AWS region
- `--dry-run` (flag): Preview changes without deploying
- Additional parameters available (see script for full list)

**Inputs**:
- Bedrock KB exports

**Outputs**:
- Deployed/updated Bedrock Knowledge Bases

**How it helps**:
- Automates Bedrock KB deployment
- Enables infrastructure as code for Bedrock

---

### 19. `create_bedrock_kbs_prod.py`

**Purpose**: Creates Bedrock Knowledge Bases for production.

**What it does**:
- Creates production Bedrock KBs
- Configures production-specific settings
- Sets up production IAM roles
- Configures production data sources

**How to run**:
```powershell
# Basic usage
python create_bedrock_kbs_prod.py

# With custom parameters
python create_bedrock_kbs_prod.py --profile my-profile --region us-west-2
```

**Parameters**: See script for available parameters

**Inputs**:
- Bedrock KB configurations

**Outputs**:
- Production Bedrock Knowledge Bases

**How it helps**:
- Streamlines production KB creation
- Ensures production best practices

---

### 20. `port_bedrock_kb_configs.py`

**Purpose**: Exports/imports Bedrock Knowledge Base configs + IAM + S3 integrations.

**What it does**:
- Exports KB configurations with IAM and S3 settings
- Imports KB configurations to new accounts/regions
- Handles IAM role and policy migration
- Handles S3 bucket configurations

**How to run**:
```powershell
# Export KB configs
python port_bedrock_kb_configs.py export --region us-east-1 --kb-id ABC123 --out bundle.json

# Import KB configs
python port_bedrock_kb_configs.py import --region us-west-2 --in bundle.json

# Dry run import
python port_bedrock_kb_configs.py import --region us-west-2 --in bundle.json --dry-run
```

**Parameters**:
- `export` or `import` (subcommand, required)
- `--profile` (string, optional): AWS profile name
- `--region` (string, required): AWS region
- `--kb-id` (string, required for export): Knowledge Base ID
- `--out` (string, optional for export): Output bundle JSON path
- `--in` (string, required for import): Input bundle JSON path
- `--no-iam` (flag): Skip exporting IAM role/policies
- `--no-s3` (flag): Skip exporting S3 integrations
- `--dry-run` (flag): Do not create/update resources (import only)

**Inputs**:
- Bedrock KB configurations (for export)
- Bundle JSON file (for import)

**Outputs**:
- Bundle JSON file (for export)
- Deployed KB configurations (for import)

**How it helps**:
- Ports Bedrock KBs between accounts/regions
- Includes all dependencies (IAM, S3)
- Supports environment migration

---

### 21. `publish_ssm_parameters.py`

**Purpose**: Publishes SSM parameters from mappings.

**What it does**:
- Reads ARN to SSM mappings
- Creates/updates SSM parameters in Parameter Store
- Handles parameter versioning
- Validates parameter values

**How to run**:
```powershell
# Basic usage
python publish_ssm_parameters.py --mapping ./arn_mappings.json

# With custom profile and region
python publish_ssm_parameters.py --mapping ./arn_mappings.json --profile my-profile --region us-west-2

# Dry run (preview changes)
python publish_ssm_parameters.py --mapping ./arn_mappings.json --dry-run
```

**Parameters**:
- `--mapping` (string, required): Path to ARN to SSM mappings JSON file
- `--profile` (string, optional): AWS profile to use
- `--region` (string, optional): AWS region
- `--dry-run` (flag): Preview changes without creating parameters

**Inputs**:
- ARN to SSM mappings JSON

**Outputs**:
- SSM parameters in Parameter Store

**How it helps**:
- Populates SSM Parameter Store for deployments
- Enables SSM-based resource references
- Supports environment-specific configurations

---

## PowerShell Scripts

### 22. `generate_comprehensive_arn_mappings.ps1`

**Purpose**: PowerShell script to generate comprehensive ARN mappings.

**What it does**:
- Generates ARN mappings across all resource types
- Consolidates mappings from multiple sources
- Creates unified mapping file

**How to run**:
```powershell
.\generate_comprehensive_arn_mappings.ps1
```

**Parameters**: See script for available parameters

**Inputs**:
- Resource exports

**Outputs**:
- Comprehensive ARN mappings

**How it helps**:
- Consolidates ARN mappings
- Provides unified mapping source

---

### 23. `replace_arns_with_ssm.ps1`

**Purpose**: PowerShell script to replace ARNs with SSM references.

**What it does**:
- Replaces ARNs in export files
- Uses SSM dynamic reference format
- Handles bulk replacements

**How to run**:
```powershell
.\replace_arns_with_ssm.ps1
```

**Parameters**: See script for available parameters

**Inputs**:
- Export files with ARNs
- ARN to SSM mappings

**Outputs**:
- Files with SSM references

**How it helps**:
- Bulk ARN replacement
- PowerShell-native implementation

---

### 24. `check_kb_storage.ps1`

**Purpose**: Checks Bedrock Knowledge Base storage usage.

**What it does**:
- Queries Bedrock KB storage metrics
- Reports storage usage per KB
- Identifies storage issues

**How to run**:
```powershell
.\check_kb_storage.ps1
```

**Parameters**: See script for available parameters

**Inputs**:
- Bedrock KB access

**Outputs**:
- Storage usage report

**How it helps**:
- Monitors KB storage
- Identifies storage optimization opportunities

---

### 25. `create_bedrock_kbs_prod.ps1`

**Purpose**: PowerShell wrapper for creating production Bedrock KBs.

**What it does**:
- Wraps Python script execution
- Sets up environment variables
- Handles PowerShell-specific requirements

**How to run**:
```powershell
.\create_bedrock_kbs_prod.ps1
```

**Parameters**: See script for available parameters

**Inputs**:
- Bedrock KB configurations

**Outputs**:
- Production Bedrock KBs

**How it helps**:
- PowerShell-native KB creation
- Environment setup automation

---

## Common Workflows

### Full Export Pipeline

```powershell
# Run complete export pipeline
python main.py --profile my-profile --region us-east-1
```

### Export Specific Resources

```powershell
# Export Connect resources only
python export_connect_resources_cdk.py --profile my-profile --region us-east-1

# Export Lex bots only
python export_lex_bots_latest.py --profile my-profile --region us-east-1

# Export Lambdas only
python export_lambdas.py --profile my-profile --region us-east-1 --filter-unused
```

### Generate Mappings

```powershell
# Build flow/module mappings
python build_flow_module_mappings.py --profile my-profile --region us-east-1

# Build Lex code hook mappings
python build_lexbot_codehook_mappings.py --profile my-profile --region us-east-1

# Generate SSM ARN mappings
python generate_ssm_arn_mappings.py --profile my-profile --region us-east-1
```

### Replace ARNs with SSM

```powershell
# Replace ARNs in exports
python replace_arns_with_ssm.py --root ./exports --mapping ./arn_mappings.json --version latest
```

### Deploy Resources

```powershell
# Deploy Lex bots
python deploy_lex_bots.py --profile my-profile --region us-east-1

# Deploy Bedrock KBs
python deploy_bedrock_kb.py --profile my-profile --region us-east-1
```

---

## Requirements

- **Python 3.x**: Required for Python scripts
- **PowerShell**: Required for `.ps1` scripts (Windows)
- **AWS CLI v2**: Required for Lex bot exports
- **boto3**: Python AWS SDK
- **AWS Credentials**: Configured via profiles or environment variables

---

## Output Directory Structure

```
export_scripts/
├── resources/
│   ├── connect/          # Connect resource exports
│   ├── lexbots/          # Lex bot exports
│   ├── lambdas/          # Lambda function exports
│   ├── iam/              # IAM role/policy exports
│   └── bedrock_kb/       # Bedrock KB exports
├── dynamodb_exports/     # DynamoDB table exports
├── flow_modules_queues_hoo_prompts_exports/      # Flow/module exports
├── flow_modules_queues_hoo_prompts_exports_replaced/  # Exports with SSM refs
└── output/              # Mapping and analysis files
    ├── flow_module_lex_bedrock_mappings.json
    ├── arn_ssm_mappings.json
    └── lex_code_hook_mappings.json
```

---

## Notes

- Most scripts default to AWS profile `ocfo_test` and region `us-east-1`
- Use `--dry-run` flags when available to preview changes
- Export scripts create directory structures automatically
- Mapping scripts require exports to be run first
- ARN replacement creates copies - originals are preserved
- Always validate exports before deploying to production

