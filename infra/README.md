# Infrastructure (CDK) Module

This directory contains the AWS CDK application that deploys Amazon Connect infrastructure for multiple domains and projects.

## Overview

The infrastructure is organized into a modular CDK application that supports:
- **Multi-domain deployment**: OFT, OFOS, OCIO, and OTR domains
- **Multi-environment support**: Dev, staging, production environments
- **CI/CD pipelines**: Automated deployment via CodePipeline
- **Infrastructure as Code**: All resources defined in CDK stacks

## Directory Structure

```
infra/
├── app.py                 # Main CDK app entry point
├── cdk.json              # CDK configuration
├── cdk.context.json      # CDK context cache
├── requirements.txt      # Python dependencies
├── config/               # Configuration modules
│   ├── domain_resources.py    # Domain-to-resource mappings
│   ├── project_profiles.py    # Project deployment profiles
│   └── lex_specs.py          # Lex bot specifications
├── flows/                # Contact flow processing pipeline
│   ├── pipeline.py           # Main transformation pipeline
│   ├── config.py             # Flow processing configuration
│   ├── arn_replacer.py       # ARN replacement logic
│   ├── attribute_rewriter.py # Attribute rewriting
│   └── ...                   # Other transform modules
├── stacks/               # CDK stack definitions
│   ├── core_stack.py         # Core Connect instance
│   ├── lambda_stack.py       # Lambda functions
│   ├── contact_flows_stack.py # Contact flows
│   ├── modules_stack.py      # Flow modules
│   ├── queues_stack.py       # Contact queues
│   ├── hours_stack.py        # Hours of operation
│   ├── bedrock_kb_stack.py   # Bedrock knowledge bases
│   ├── dynamodb_stack.py     # DynamoDB tables
│   ├── pipeline_stack.py     # CI/CD pipeline
│   └── deploy_stage.py        # Deployment orchestration
└── utils/                # Utility functions
    ├── flow_inventory.py     # Lambda discovery from flows
    └── jinja.py              # Template rendering
```

## Architecture

### Deployment Modes

The infrastructure supports two deployment modes:

1. **Pipeline Mode** (`DEPLOY_PIPELINES=true`): Deploys CI/CD pipelines that automatically deploy stacks on code changes
2. **Direct Mode** (default): Deploys core stacks directly without pipelines

### Instance Configuration

The application deploys four Connect instances:

- **`otr-aws-dev`**: OTR (Office of Technology Resources) - Shared resources
- **`ofos-aws-dev`**: OFOS (Office of Finance and Operations Support) - DIFS workload
- **`oft-aws-dev`**: OFT (Office of Finance and Treasury) - CCU and Unclaimed Property
- **`ocio-aws-dev`**: OCIO (Office of the Chief Information Officer) - Service Desk

Each instance:
- Has its own KMS keys (configured via environment variables)
- Uses a project profile to control what resources are deployed
- Maps to a domain configuration for flows, modules, and Lex bots

### Stack Dependencies

```
CoreStack (foundational resources)
    ↓
LambdaStack, DynamoDBStack, QueuesStack, HoursStack, BedrockKBStack
    ↓
ModulesStack (depends on CoreStack, LambdaStack)
    ↓
ContactFlowsStack (depends on CoreStack, LambdaStack, ModulesStack, QueuesStack, HoursStack)
    ↓
ExternalRefsStack (depends on all other stacks)
    ↓
InQueueFlowStack (depends on CoreStack, QueuesStack)
```

## Configuration

### Environment Variables

**Required**:
- `ENVIRONMENT`: Environment name (e.g., "dev", "staging", "prod")
- `AWS_ACCOUNT_ID`: AWS account ID (or use `CDK_DEFAULT_ACCOUNT`)
- `AWS_REGION`: AWS region (or use `CDK_DEFAULT_REGION`)

**KMS Configuration** (if `USE_KMS=true`):
- `{INSTANCE}_S3_KMS_KEY_ARN`: S3 KMS key ARN for each instance (e.g., `OTR_AWS_DEV_S3_KMS_KEY_ARN`)
- `{INSTANCE}_DEFAULT_KMS_KEY_ARN`: Default KMS key ARN for each instance (e.g., `OTR_AWS_DEV_DEFAULT_KMS_KEY_ARN`)

**Pipeline Configuration** (if `DEPLOY_PIPELINES=true`):
- `CODESTAR_CONNECTION_ARN`: CodeStar Connections ARN for GitHub
- `REPOSITORY_FULL_NAME`: GitHub repository (e.g., "org/repo")
- `REPOSITORY_BRANCH`: Branch name (e.g., "main")

**Optional**:
- `USE_KMS`: Enable KMS encryption (default: true)
- `RETAIN_CONNECT_INSTANCE`: Retain Connect instance on deletion (default: false)
- `DEPLOY_PIPELINES`: Deploy CI/CD pipelines (default: false)
- `VPC_ID`: VPC ID for Lambda VPC deployment
- `SUBNET_TYPE`: Subnet type (PRIVATE_WITH_EGRESS, PRIVATE_ISOLATED)
- `DDB_ENDPOINT`: DynamoDB VPC endpoint URL
- `S3_ENDPOINT`: S3 VPC endpoint URL

### Project Profiles

Project profiles define what resources are deployed for each project:

- **`oft.aws`**: OFT + CCU workloads (Unclaimed Property and Central Collection Unit)
- **`ofos.aws`**: DIFS workload (Office of Finance and Operations Support)
- **`ocio.aws`**: OCIO Service Desk workloads
- **`otr.aws`**: OTR shared resources placeholder

See `config/project_profiles.py` for detailed configuration.

### Domain Resources

Domain resources map domains to their flow templates, modules, and Lex bots:

- **`oft`**: CCU and Unclaimed Property flows, modules, and bots
- **`ofos`**: DIFS flows, modules, and bots
- **`ocio`**: Service Desk flows, modules, and bots
- **`otr`**: Shared resources (agent whisper flow only)

See `config/domain_resources.py` for detailed mappings.

## Getting Started

### Prerequisites

1. **Python 3.11+**: Required for CDK
2. **AWS CDK CLI**: Install via `npm install -g aws-cdk@2`
3. **AWS Credentials**: Configured via AWS CLI or environment variables
4. **Dependencies**: Install via `pip install -r requirements.txt`

### Installation

```bash
cd infra
pip install -r requirements.txt
```

### Deployment

#### Direct Deployment (Core Stacks Only)

```bash
# Set environment variables
$env:ENVIRONMENT = "dev"
$env:AWS_ACCOUNT_ID = "123456789012"
$env:AWS_REGION = "us-west-2"
$env:USE_KMS = "true"
$env:OTR_AWS_DEV_S3_KMS_KEY_ARN = "arn:aws:kms:..."
$env:OTR_AWS_DEV_DEFAULT_KMS_KEY_ARN = "arn:aws:kms:..."

# Synthesize CloudFormation templates
cdk synth

# Deploy (or use deploy script)
cdk deploy --all
```

#### Pipeline Deployment

```bash
# Set environment variables
$env:ENVIRONMENT = "dev"
$env:DEPLOY_PIPELINES = "true"
$env:CODESTAR_CONNECTION_ARN = "arn:aws:codestar-connections:..."
$env:REPOSITORY_FULL_NAME = "org/repo"
$env:REPOSITORY_BRANCH = "main"

# Deploy pipeline stacks
cdk deploy --all
```

### Using Deployment Scripts

See `../scripts/deploy-connect-stacks.ps1` for PowerShell deployment script.

## Module Documentation

### Configuration (`config/`)

- **Purpose**: Declarative configuration for domains, projects, and Lex bots
- **Key Files**:
  - `domain_resources.py`: Maps domains to flow/module templates
  - `project_profiles.py`: Defines deployment profiles with feature flags
  - `lex_specs.py`: Central catalog of Lex bot and alias metadata
- **See**: `config/README.md` for detailed documentation

### Flow Processing (`flows/`)

- **Purpose**: Composable pipeline for transforming Connect flow templates
- **Key Features**:
  - ARN replacement (hardcoded ARNs → SSM dynamic references)
  - Attribute rewriting (queues, modules, Lex bots)
  - Action normalization (identifier sanitization)
  - Metadata cleaning (editor artifacts removal)
- **See**: `flows/README.md` for detailed documentation

### Stacks (`stacks/`)

- **Purpose**: CDK stack definitions for AWS resources
- **Key Stacks**:
  - `CoreStack`: Connect instance, S3 storage, SAML, KMS
  - `LambdaStack`: Lambda functions and IAM roles
  - `ContactFlowsStack`: Contact flows using flow processing pipeline
  - `ModulesStack`: Reusable flow modules
  - `QueuesStack`: Contact queues and routing profiles
  - `HoursStack`: Hours of operation
  - `BedrockKBStack`: Bedrock knowledge bases for FAQ bots
  - `PipelineStack`: CI/CD pipeline for automated deployments
- **See**: `stacks/README.md` for detailed documentation

### Utilities (`utils/`)

- **Purpose**: Shared utility functions
- **Key Functions**:
  - `flow_inventory.py`: Discovers Lambda functions referenced in flows
  - `jinja.py`: Renders templates with SSM parameter references
- **See**: `utils/README.md` for detailed documentation

## SSM Parameter Naming Convention

All resources publish SSM parameters using a consistent pattern:

```
/connect/{project}/{environment}/{resource-type}/{resource-name}/{attribute}
```

Examples:
- `/connect/dc-ocfo/dev/instance/arn`
- `/connect/dc-ocfo/dev/lambda/faq-content/arn`
- `/connect/dc-ocfo/dev/queue/basic`
- `/connect/dc-ocfo/dev/flow/main`
- `/connect/dc-ocfo/dev/module/broadcast`
- `/connect/dc-ocfo/dev/hours/ccu`
- `/connect/dc-ocfo/dev/lex/main-menu/alias`

## Development Workflow

### Adding a New Flow

1. Export flow from Connect UI as JSON
2. Place in `connect_flows/{domain}/` directory
3. Update `config/domain_resources.py` to include flow in `flow_files`
4. Update `config/project_profiles.py` to include flow in `FlowFeatureSet` if needed
5. Deploy via CDK

### Adding a New Lambda Function

1. Create function code in `lambda/{function-name}/`
2. Add `requirements.txt` if dependencies needed
3. Update `stacks/lambda_stack.py` to include function
4. Add to project profile's `lambda_whitelist` if needed
5. Deploy via CDK

### Adding a New Lex Bot

1. Export bot from Lex V2 console
2. Place export in `lex_bots/` directory
3. Update `config/lex_specs.py` with bot specification
4. Update `config/domain_resources.py` with bot folder prefix
5. Deploy via CDK

## Testing

### Synthesize Templates

```bash
cdk synth
```

### Diff Changes

```bash
cdk diff
```

### Validate Stack

```bash
cdk validate
```

## Troubleshooting

### Common Issues

1. **Missing Environment Variables**: Ensure all required environment variables are set
2. **KMS Key Access**: Verify KMS key ARNs are correct and accessible
3. **SSM Parameter Not Found**: Check that dependent stacks are deployed first
4. **VPC Configuration**: Ensure VPC endpoints are configured if using VPC for Lambdas

### Debugging

- Check CloudFormation events in AWS Console
- Review CDK synthesis output in `cdk.out/`
- Check CloudWatch Logs for Lambda function errors
- Verify SSM parameters exist and have correct values

## Related Documentation

- **Configuration**: See `config/README.md`
- **Flow Processing**: See `flows/README.md`
- **Stacks**: See `stacks/README.md`
- **Utilities**: See `utils/README.md`
- **Lambda Functions**: See `../lambda/README.md`
- **Lex Bots**: See `../lex_bots/README.md`
- **Connect Flows**: See `../connect_flows/README.md`

## References

- [AWS CDK Documentation](https://docs.aws.amazon.com/cdk/)
- [Amazon Connect Documentation](https://docs.aws.amazon.com/connect/)
- [CDK Python API Reference](https://docs.aws.amazon.com/cdk/api/v2/python/)

