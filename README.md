## DC OCFO Amazon Connect CDK 

This repository deploys a complete Amazon Connect contact center infrastructure using AWS CDK (Python 3.11+). The solution follows infrastructure-as-code principles, organizing resources into modular stacks with clear separation of concerns. It dynamically injects SSM parameter references into contact flow JSONs at deployment time, eliminating hard-coded ARNs and enabling environment-specific configurations.

### Architecture Overview

The infrastructure is deployed through a CI/CD pipeline using AWS CodePipeline, which orchestrates the synthesis and deployment of multiple interdependent stacks. Resources are encrypted at rest using customer-managed KMS keys, and cross-stack dependencies are managed through AWS Systems Manager Parameter Store, ensuring secure and maintainable infrastructure.

### Repository Layout
- `infra/`: CDK application and stack definitions
  - `stacks/`: Individual stack modules (Core, Hours, Queues, Modules, Lambda, DynamoDB, External Refs, Contact Flows, Pipeline)
- `connect_flows/`: Source JSON contact flow definitions (CCU Main Flow, OFT Unclaimed Property Flow, Service Desk flows, modules)
- `lambda/`: Lambda function source code (FAQ retrieval, AD integration, VIP check, Zendesk integration)
- `scripts/`: PowerShell deployment and utility scripts
  - `bootstrap.ps1`: CDK bootstrapping script for initial setup
  - `deploy.ps1`: Main deployment script for pipeline and stacks
  - `destroy.ps1`: Teardown script for removing all stacks
  - `cleanup-lex-slr.ps1`: Utility to clean up Lex service-linked roles
  - `cleanup-pipeline-buckets.ps1`: Utility to clean up pipeline artifacts buckets
  - `convert-audio-to-mp3.ps1`: Audio conversion utility for prompts
  - `kms_policy/`: KMS key policy templates and documentation for cross-account access
- `docs/`: Additional documentation (KMS policies, rollback best practices)

### Infrastructure Stacks

#### CoreStack
Establishes the foundation of the Connect infrastructure:
- **Amazon Connect Instance**: Contact center instance with inbound calls, contact flow logs, Contact Lens, and early media enabled
- **S3 Artifacts Bucket**: Encrypted bucket for call recordings, exports, and prompt audio files with versioning and SSL enforcement
- **KMS Key Management**: Cross-account KMS key imports with IAM roles for secure key usage
- **CloudWatch Log Groups**: Centralized logging for contact flows with retention policies
- **SSM Parameters**: Publishes instance ARN, ID, and artifacts bucket name for cross-stack consumption

#### HoursStack
Defines business hours of operation for different departments:
- **CCU Hours**: Central Collection Unit operating hours (Monday-Friday, 8:15 AM - 4:30 PM ET)
- **OFT Hours**: Office of Finance and Treasury hours (Monday-Friday, 8:00 AM - 4:30 PM ET)
- **OCIO Hours**: Office of the Chief Information Officer Service Desk hours (Monday-Friday, 8:00 AM - 5:00 PM ET)
- Each hours configuration is published to SSM with both ARN and ID parameters for flexible flow referencing

#### QueuesStack
Creates contact queues and routing profiles based on business requirements:
- **OFT Queues**: Search, Claims Property, Holder Report, Audit Letter, Other Letters
- **CCU Queues**: Car Boot, DMV, Harris, Other
- **Service Desk Queues**: Application Request, Equipment Request, Other Requests, VIP Queue, VPN Query, Status Check
- **Default Routing Profile**: Configures media concurrency and default outbound queue
- All queue ARNs are published to SSM for dynamic flow composition

#### ModulesStack
Deploys reusable contact flow modules:
- **BroadcastModule**: Announcement module for system-wide messages
- **Emergency/Weather Module**: Emergency and weather-related announcements
- Module ARNs and IDs are stored in SSM for reference by main contact flows

#### InQueueFlowStack
Creates a minimal customer queue flow used for event hooks:
- Simple `CUSTOMER_QUEUE` type flow that handles in-queue events
- Published to SSM for reference by main flows' event hook configurations

#### ExternalRefsStack
Manages external service integrations and shared resources:
- **Amazon Lex V2 Bots**: Creates and configures Lex bots for OFT menu, CCU FAQ, CCU main menu (English/Spanish), and Service Desk main menu
- **Amazon Q in Connect (Wisdom)**: Knowledge base with S3 integration for FAQ content, associated with a Wisdom assistant
- **Connect Prompts**: Deploys audio prompts to S3 and creates Connect prompt resources
- **Survey Flow**: Post-contact survey flow for customer feedback
- All external resource ARNs are published to SSM for use by contact flows

#### DynamoDbStack
Provides data persistence layer:
- **FAQ Content Table**: DynamoDB table with customer-managed KMS encryption, point-in-time recovery enabled, and pay-per-request billing
- Table name and ARN published to SSM for Lambda function configuration

#### LambdaStack
Deploys serverless compute functions with VPC integration:
- **FAQ Content Retrieval**: Retrieves FAQ content from DynamoDB and S3
- **AD Integration API**: Integrates with Active Directory for user authentication and password management
- **VIP Check Lambda**: Validates VIP status for call routing
- **Zendesk Ticket Status Check**: Retrieves ticket status from Zendesk
- All functions include:
  - Environment variable encryption using KMS
  - CloudWatch Logs with retention policies
  - IAM roles with least-privilege permissions
  - VPC deployment support for private network access
  - Connect invocation permissions scoped to the instance

#### ContactFlowsStack
Orchestrates contact flow deployment with dynamic parameter injection:
- **CCU Main Flow**: Main contact flow for Central Collection Unit (uses OCIO hours)
- **OFT Unclaimed Property Flow**: Flow for unclaimed property inquiries
- **CCU Customer Queue Flow**: Customer queue handling for CCU (`CUSTOMER_QUEUE` type)
- **OFT Customer Queue Flow**: Customer queue handling for OFT (`CUSTOMER_QUEUE` type)
- **Service Desk Main Flow**: Service Desk main contact flow (OCIO)
- **Service Desk Status Check Flow**: Self-service status check flow for ticket inquiries
- **Service Desk Customer Queue Flow**: Customer queue handling for Service Desk (`CUSTOMER_QUEUE` type)
- **Flow Processing**: 
  - Replaces hard-coded ARNs with SSM dynamic references (`{{resolve:ssm:...}}`)
  - Injects hours of operation IDs, queue ARNs, module ARNs, Lambda ARNs, Lex aliases, and Wisdom assistant ARNs
  - Normalizes action identifiers and transitions
  - Configures event hooks for customer queue and survey flows
  - Handles Service Desk flow-specific parameter injection (VIP check, Zendesk integration, callback Lex bot)

#### PipelineStack
Implements CI/CD automation:
- **CodePipeline**: Automated deployment pipeline with GitHub integration via CodeStar Connections
- **Synthesis Stage**: Builds CDK app, installs dependencies, and synthesizes CloudFormation templates
- **Deploy Stage**: Deploys all application stacks in dependency order
- **Rollback Automation**: EventBridge rule triggers Lambda function to clean up resources on pipeline failure
- **Service-Linked Roles**: Ensures required service-linked roles exist for CodeBuild and Lex V2

### Deployment Architecture

The solution uses a two-stage deployment model:

1. **Pipeline Stack Deployment**: Manually deploy the pipeline stack, which creates the CI/CD infrastructure
2. **Application Stack Deployment**: The pipeline automatically deploys all application stacks whenever code is pushed to the configured branch

This approach separates infrastructure (pipeline) from application code, allowing independent updates while maintaining a fully automated deployment process.

### Prerequisites
- Python 3.11
- Node.js 18+ (CDK v2 requires Node.js)
- AWS CLI configured with appropriate credentials
- CDK v2 installed globally (`npm i -g aws-cdk`)
- Access to cross-account KMS keys (if using cross-account key management)

### Quick Start (PowerShell)

```powershell
# Set required KMS key ARNs (cross-account keys from another account)
$env:S3_KMS_KEY_ARN = 'arn:aws:kms:us-east-1:ACCOUNT_ID:key/YOUR-S3-KEY-ID'
$env:DEFAULT_KMS_KEY_ARN = 'arn:aws:kms:us-east-1:ACCOUNT_ID:key/YOUR-DEFAULT-KEY-ID'

# Bootstrap CDK (first time per account/region)
.\scripts\bootstrap.ps1 -Account YOUR_ACCOUNT_ID -Region us-east-1

# Deploy via pipeline (creates/updates CodePipeline + all stacks)
.\scripts\deploy.ps1 `
  -Project dc-ocfo `
  -Environment dev `
  -Account YOUR_ACCOUNT_ID `
  -Region us-east-1 `
  -S3KmsKeyArn $env:S3_KMS_KEY_ARN `
  -DefaultKmsKeyArn $env:DEFAULT_KMS_KEY_ARN
```

### Pipeline Configuration

For GitHub integration via CodeStar Connections, set these environment variables before deploying:

```powershell
$env:CODESTAR_CONNECTION_ARN = 'arn:aws:codeconnections:us-east-1:ACCOUNT_ID:connection/CONNECTION_ID'
$env:REPOSITORY_FULL_NAME    = 'org/repo'  # e.g. 'my-org/my-repo'
$env:REPOSITORY_BRANCH       = 'main'      # or your branch name
```

### Environment Variables

**Required for deployment** (cross-account KMS keys):
```powershell
$env:S3_KMS_KEY_ARN = 'arn:aws:kms:region:account:key/key-id'      # KMS key for S3 bucket encryption
$env:DEFAULT_KMS_KEY_ARN = 'arn:aws:kms:region:account:key/key-id'  # KMS key for other services
```

**Required for CodePipeline source**:
```powershell
$env:CODESTAR_CONNECTION_ARN = 'arn:aws:codeconnections:region:account:connection/connection-id'
$env:REPOSITORY_FULL_NAME    = 'org/repo'     # GitHub organization/repository
$env:REPOSITORY_BRANCH       = 'main'         # Branch name for pipeline to monitor
```

**Optional configuration**:
```powershell
$env:AWS_PROFILE = 'profile-name'            # AWS named profile for local development
$env:JSII_SILENCE_WARNING_DEPRECATED_NODE_VERSION = 'true'  # Suppress Node.js version warnings
$env:VPC_ID = 'vpc-xxxxx'                    # VPC ID for Lambda deployment in private subnets (used by deploy.ps1)
$env:VpcId = 'vpc-xxxxx'                     # Alternative parameter name for deploy.ps1 script
$env:DDB_ENDPOINT = 'https://dynamodb.region.amazonaws.com'  # DynamoDB VPC endpoint (if using VPC)
$env:S3_ENDPOINT = 'https://s3.region.amazonaws.com'        # S3 VPC endpoint (if using VPC)
$env:SubnetType = 'PRIVATE_WITH_EGRESS'      # Subnet type for Lambda VPC deployment (PRIVATE_WITH_EGRESS, PRIVATE_ISOLATED, ISOLATED)
$env:RETAIN_CONNECT_INSTANCE = 'true'        # Retain Connect instance/SLR on stack deletion (default 'false')
```

**CDK context** (set automatically by scripts, or manually for direct CDK commands):
```powershell
$env:CDK_DEFAULT_ACCOUNT = 'YOUR_ACCOUNT_ID'
$env:CDK_DEFAULT_REGION  = 'us-east-1'
```

### CDK Context Parameters

The app uses CDK context for configuration:
- `-c project=dc-ocfo` - Project identifier used for resource naming
- `-c environment=dev` - Environment name (dev, staging, prod, etc.)
- `-c retain_connect_instance=true|false` - Mirrors `RETAIN_CONNECT_INSTANCE` env var

### SSM Parameter Organization

All resources publish their identifiers to SSM Parameter Store under `/connect/{project}/{environment}/...`:

**Instance Parameters**:
- `instance/id` - Connect instance ID
- `instance/arn` - Connect instance ARN

**Hours Parameters**:
- `hours/ccu`, `hours/ccu/id` - CCU hours ARN and ID
- `hours/oft`, `hours/oft/id` - OFT hours ARN and ID
- `hours/ocio`, `hours/ocio/id` - OCIO hours ARN and ID

**Queue Parameters**:
- `queue/search`, `queue/claims-property`, `queue/holder-report`, etc. - Queue ARNs

**Module Parameters**:
- `module/broadcast`, `module/broadcast/id` - Broadcast module ARN and ID
- `module/emergency`, `module/emergency/id` - Emergency module ARN and ID

**Flow Parameters**:
- `flow/inqueue` - In-queue flow ARN
- `flow/ccu/customer-queue` - CCU customer queue flow ARN
- `flow/oft/customer-queue` - OFT customer queue flow ARN (if deployed)
- `flow/sd/main` - Service Desk main flow ARN
- `flow/sd/statuscheck` - Service Desk status check flow ARN
- `flow/sd/customer-queue` - Service Desk customer queue flow ARN

**Lambda Parameters**:
- `lambda/faq-content/arn` - FAQ content retrieval Lambda ARN
- `lambda/ad-integration/arn` - AD integration Lambda ARN
- `lambda/vip-check/arn` - VIP check Lambda ARN
- `lambda/zendesk-status/arn` - Zendesk status Lambda ARN

**External Service Parameters**:
- `lex/oft/menu/alias` - OFT menu Lex bot alias ARN
- `lex/ccu/faq/alias` - CCU FAQ Lex bot alias ARN
- `lex/ccu/mainmenu/aliasOrBot` - CCU main menu Lex bot alias ARN
- `lex/ccu/mainmenu/es/alias` - CCU main menu Spanish Lex bot alias ARN
- `lex/sd/mainmenu/alias` - Service Desk main menu Lex bot alias ARN
- `wisdom/assistant/arn` - Amazon Q Wisdom assistant ARN
- `prompt/shortmusic/arn` - Short music prompt ARN
- `flow/survey` - Survey flow ARN

**DynamoDB Parameters**:
- `ddb/faq-content/name` - DynamoDB table name
- `ddb/faq-content/arn` - DynamoDB table ARN

**IAM Parameters**:
- `iam/kms-cross-account/role-arn` - Cross-account KMS access role ARN

These parameters enable contact flows to resolve resource references dynamically at runtime, eliminating hard-coded ARNs and supporting multi-environment deployments.

### Infrastructure Best Practices

The implementation follows AWS Well-Architected Framework principles:

- **Security**: All resources encrypted at rest using customer-managed KMS keys; IAM roles follow least-privilege access; VPC deployment for Lambda functions; SSL/TLS enforced for S3 buckets
- **Reliability**: Stack dependencies ensure proper deployment order; CloudFormation rollback on failures; retention policies for log groups and DynamoDB point-in-time recovery
- **Performance**: DynamoDB pay-per-request billing scales automatically; Lambda functions optimized with appropriate timeouts and memory limits
- **Cost Optimization**: On-demand DynamoDB billing; Lambda pay-per-use model; CloudWatch Logs retention policies prevent unbounded storage costs
- **Operational Excellence**: Infrastructure as Code with version control; automated CI/CD pipeline; centralized logging and monitoring; SSM Parameter Store for configuration management
- **Sustainability**: Efficient resource utilization with serverless architectures; automated scaling reduces idle resource consumption

### Utility Scripts

The `scripts/` directory contains several PowerShell utilities:

- **`bootstrap.ps1`**: Bootstraps CDK in the target AWS account/region. Creates necessary S3 buckets and IAM roles for CDK deployments.
- **`deploy.ps1`**: Main deployment script that handles CDK synthesis and deployment. Supports environment variable loading from `.env` files and parameter validation.
- **`destroy.ps1`**: Comprehensive teardown script that removes all stacks in dependency order. Includes optional bootstrap removal and cleanup verification.
- **`cleanup-lex-slr.ps1`**: Utility to clean up Lex V2 service-linked roles that may be left behind after stack deletion.
- **`cleanup-pipeline-buckets.ps1`**: Utility to clean up CodePipeline artifact buckets that may persist after pipeline deletion.
- **`convert-audio-to-mp3.ps1`**: Audio conversion utility for preparing prompt audio files.

### KMS Policy Configuration

The `scripts/kms_policy/` directory contains templates and documentation for configuring cross-account KMS key access:
- Key policy templates for Account A (key owner)
- IAM policy templates for Account B (resource owner)
- Consolidated policy examples
- Documentation on cross-account KMS access patterns

See `scripts/kms_policy/README.md` for detailed configuration instructions.

### Notes

- Contact flow JSONs in `connect_flows/` are processed at deployment time to inject SSM dynamic references. Update these files and redeploy to modify IVR logic.
- Lambda functions are bundled from source during deployment using CDK's Python bundling feature.
- The pipeline automatically handles stack dependencies and deployment order.
- Cross-account KMS key usage requires proper key policies and IAM role configurations in both accounts. See `scripts/kms_policy/` for templates.
- The `UserAuthentication-Flow.json` exists in `connect_flows/` but is not currently deployed by the CDK stack. It may be deployed manually or integrated in future updates.
- VPC configuration for Lambda functions is optional. If `VPC_ID` is not provided, Lambda functions deploy without VPC attachment.

### Manual Deployment (Without Pipeline)

If deploying directly without the pipeline:

```powershell
cd infra
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
npm install -g aws-cdk@2
$env:JSII_SILENCE_WARNING_DEPRECATED_NODE_VERSION = "true"

# Set required environment variables
$env:PROJECT = 'dc-ocfo'
$env:ENVIRONMENT = 'dev'
$env:AWS_ACCOUNT_ID = 'YOUR_ACCOUNT_ID'
$env:AWS_REGION = 'us-east-1'
$env:S3_KMS_KEY_ARN = 'arn:aws:kms:us-east-1:ACCOUNT_ID:key/YOUR-S3-KEY-ID'
$env:DEFAULT_KMS_KEY_ARN = 'arn:aws:kms:us-east-1:ACCOUNT_ID:key/YOUR-DEFAULT-KEY-ID'
$env:CODESTAR_CONNECTION_ARN = 'arn:aws:codeconnections:us-east-1:ACCOUNT_ID:connection/CONNECTION_ID'
$env:REPOSITORY_FULL_NAME = 'org/repo'
$env:REPOSITORY_BRANCH = 'main'

# Synthesize CloudFormation templates
cdk synth -c project=dc-ocfo -c environment=dev

# Deploy all stacks
cdk deploy -c project=dc-ocfo -c environment=dev --require-approval never
```

Note: Manual deployment requires deploying stacks in dependency order or using `cdk deploy --all` to handle dependencies automatically. The pipeline stack deployment is recommended for production use.

### Teardown

To remove all stacks and resources:

```powershell
.\scripts\destroy.ps1 `
  -Project dc-ocfo `
  -Environment dev `
  -Account YOUR_ACCOUNT_ID `
  -Region us-east-1
```

The destroy script handles stack deletion in reverse dependency order and includes cleanup verification. Use the `-RemoveBootstrap` switch to also remove CDK bootstrap resources (use with caution).



$env:AWS_REGION = 'us-east-1'
$env:AWS_DEFAULT_REGION = 'us-east-1'
$env:AWS_SDK_LOAD_CONFIG = '1'
$env:PROJECT        = 'ocio-cdk'
$env:ENVIRONMENT    = 'dev'
$env:AWS_ACCOUNT_ID = '538393771272'
$env:AWS_PROFILE    = 'ocfo_dev'
$env:CODESTAR_CONNECTION_ARN = 'arn:aws:codeconnections:us-east-1:538393771272:connection/e647389d-8150-4330-8ac1-bffb81753db8'
$env:VpcId = 'vpc-0c61a173fa86ac820' 
$env:DEFAULT_KMS_KEY_ARN = 'arn:aws:kms:us-east-1:061051261798:key/dc117711-354c-4db6-96d3-dccb4673220c'
$env:S3_KMS_KEY_ARN = 'arn:aws:kms:us-east-1:061051261798:key/5f8df121-c8bd-4c0a-9a77-ccfce821433e'
$env:REPOSITORY_FULL_NAME = 'OCFO/Ocio_Aws_Connect'
$env:REPOSITORY_BRANCH = 'main'
$env:ENABLE_CDK_NAG = '0'
$env:SKIP_DOCKER_BUNDLING = '0'
