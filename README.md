## DC OCFO Amazon Connect CDK 

This repository deploys a complete Amazon Connect contact center infrastructure using AWS CDK (Python 3.11+). The solution follows infrastructure-as-code principles, organizing resources into modular stacks with clear separation of concerns. It dynamically injects SSM parameter references into contact flow JSONs at deployment time, eliminating hard-coded ARNs and enabling environment-specific configurations.

### Architecture Overview

The infrastructure is deployed through a CI/CD pipeline using AWS CodePipeline, which orchestrates the synthesis and deployment of multiple interdependent stacks. Resources are encrypted at rest using customer-managed KMS keys, and cross-stack dependencies are managed through AWS Systems Manager Parameter Store, ensuring secure and maintainable infrastructure.

### Repository Layout
- `infra/`: CDK application and stack definitions
  - `app.py`: Main CDK application entry point that instantiates PipelineStack
  - `stacks/`: Individual stack modules (Core, Hours, Queues, Modules, Lambda, DynamoDB, External Refs, Contact Flows, Pipeline, Deploy Stage)
  - `config/`: Configuration files for Lex bot specifications (`lex_specs.py`)
  - `flows/`: Flow processing pipeline utilities (ARN replacement, attribute rewriting, action normalization, token registry)
- `connect_flows/`: Source JSON contact flow definitions (CCU Main Flow, OFT Unclaimed Property Flow, Service Desk flows, modules)
- `lambda/`: Lambda function source code (FAQ retrieval, AD integration, VIP check, Zendesk integration, QIC dynamic agent, prompts, service-linked role manager)
- `lex_bots/`: Lex V2 bot export definitions (discovered automatically during deployment)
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
- **Amazon Connect Instance**: Contact center instance with inbound calls, outbound calls, contact flow logs, Contact Lens, and early media enabled. Uses CONNECT_MANAGED identity management. Deletion policy configurable via `RETAIN_CONNECT_INSTANCE` (default: DELETE).
- **Service-Linked Role Management**: Custom resource Lambda ensures Amazon Connect service-linked role exists before instance creation. Role is retained on stack deletion for reuse.
- **S3 Artifacts Bucket**: Encrypted bucket for call recordings, chat transcripts, scheduled reports, and prompt audio files. Features:
  - Customer-managed KMS encryption (when `USE_KMS=true`) or S3-managed encryption
  - Versioning enabled
  - SSL/TLS enforcement
  - Block public access enabled
  - Removal policy: RETAIN
  - Bucket prefix structure: `{environment}/{resource-type}/` (e.g., `dev/call-recordings/`)
- **Instance Storage Configurations**: Configures S3 storage for:
  - Call recordings (`CALL_RECORDINGS`)
  - Chat transcripts (`CHAT_TRANSCRIPTS`)
  - Scheduled reports (`SCHEDULED_REPORTS`)
  - Uses default KMS key for Connect storage encryption (separate from S3 bucket encryption key)
- **Cross-Account KMS Access Role**: IAM role (`AccountB-With-AccountA-KMSKey-Role-{env}`) that enables:
  - S3 Put/Get with SSE-KMS using S3 KMS key (via S3 service only)
  - KMS operations on default key via allowed services list (Connect, Lex, Lambda, DynamoDB, etc.)
  - Published to SSM for cross-account access configuration
- **CloudWatch Log Groups**: Centralized logging for contact flows (`/aws/connect/{project}/{environment}/flows`) with 1-year retention
- **SSM Parameters**: Publishes instance ARN, ID, artifacts bucket name, and KMS cross-account role ARN for cross-stack consumption

#### HoursStack
Defines business hours of operation for different departments:
- **CCU Hours**: Central Collection Unit operating hours (Monday-Friday, 8:15 AM - 4:30 PM ET, America/New_York timezone)
- **CCU Callback Hours**: CCU callback scheduling hours (Monday-Friday, 8:15 AM - 4:30 PM ET) - mirrors CCU business hours
- **OFT Hours**: Office of Finance and Treasury hours (Monday-Friday, 8:00 AM - 4:30 PM ET, America/New_York timezone)
- **OFT Callback Hours**: OFT callback scheduling hours (Monday-Friday, 8:00 AM - 4:30 PM ET) - used by OFT Customer Queue flow
- **OCIO Hours**: Office of the Chief Information Officer Service Desk hours (Monday-Friday, 8:00 AM - 5:00 PM ET, America/New_York timezone)
- **OCIO Callback Hours**: Service Desk callback scheduling hours (Monday-Friday, 8:00 AM - 5:00 PM ET) - used by Service Desk Customer Queue flow
- Each hours configuration is published to SSM with both ARN and ID parameters for flexible flow referencing:
  - ARN parameters: Used for queue associations
  - ID parameters: Used for contact flow hours checks

#### QueuesStack
Creates contact queues and routing profiles based on business requirements:
- **OFT Queues** (using OFT hours):
  - Search Queue (`OCFO_UP_SearchQueue`)
  - Claims Property Queue (`OCFO_UP_ClaimsPropertyQueue`)
  - Holder Report Queue (`OCFO_UP_HolderReportQueue`)
  - Audit Letter Queue (`OCFO_UP_AuditLetterQueue`)
  - Other Letters Queue (`OCFO_UP_OtherLettersQueue`)
  - OFT Unclaimed Property Callback Queue (`OFT_UnclaimedProperty_CallbackQueue`) - uses OFT callback hours
- **CCU Queues** (using CCU hours):
  - Car Boot Queue (`CarBootQueue`)
  - DMV Queue (`DMVQueue`)
  - Harris Queue (`HarrisQueue`)
  - Other Queue (`OtherQueue`)
- **Service Desk Queues** (using OCIO hours):
  - Application Request Queue (`OCFO_SD_ApplicationRequest`)
  - Equipment Request Queue (`OCFO_SD_EquipmentRequest`)
  - Other Requests Queue (`OCFO_SD_OtherRequests`)
  - VIP Queue (`OCFO_SD_VIPQueue`)
  - VPN Query Queue (`OCFO_SD_VPNQuery`)
  - Status Check Queue (`OCFO_SD_StatusCheck`)
  - Default Queue (`OCFO_SD_DefaultQueue`)
- **DIFS Queues** (using CCU hours):
  - DIFS General Queue (`OCFO_DIFS_GeneralQueue`)
  - DIFS Callback Queue (`OCFO_DIFS_CallbackQueue`)
- **Basic Queue** (using OCIO hours): Used by User Authentication module (`BasicQueue`)
- **Default Routing Profile**: Configures media concurrency (1 voice channel) and default outbound queue (Search Queue). Deletion policy: RETAIN (must be manually deleted before queues)
- All queue ARNs are published to SSM for dynamic flow composition. Queue names support aliases (e.g., `ServiceDeskDefaultQueue` → `Service Desk Default Queue`)

#### ModulesStack
Deploys reusable contact flow modules with dynamic parameter injection:
- **BroadcastModule**: Announcement module for system-wide messages. Injects Lambda ARNs, queue parameters, and Lex attribute parameters from SSM.
- **Emergency/Weather Module**: Emergency and weather-related announcements. Injects Lambda ARNs and queue parameters.
- **Extra Modules**: Automatically discovers and deploys additional modules from `connect_flows/modules/` directory (excluding BroadcastModule and Emergency-Weather Module). Examples:
  - SMS Module (`SMS-Module`) - published as `/module/sms` and `/module/sms/id`
  - Reference Number Module (`OFT-CCU-ReferenceNumberModule`)
  - Letter ID Module (`OFT-Unclaimed-Property-GetLetterID-Module`)
- **Module Processing Pipeline**:
  - Injects Lambda function ARNs from `lambda_params_by_name` mapping
  - Replaces hard-coded queue ARNs with SSM dynamic references using `queue_params` mapping
  - Injects Lex bot alias ARNs into Attributes maps using `lex_attribute_params`
  - Strips editor metadata (audio arrays) not accepted by Connect API
  - Normalizes action transitions (ensures timeout error branches for `GetParticipantInput` actions)
  - Deduplicates error transitions by ErrorType
- Module ARNs and IDs are stored in SSM for reference by main contact flows. Module parameter paths are tracked in `module_param_paths` for flow injection.

#### InQueueFlowStack
Creates a minimal customer queue flow used for event hooks:
- Simple `CUSTOMER_QUEUE` type flow that handles in-queue events
- Published to SSM for reference by main flows' event hook configurations

#### ExternalRefsStack
Manages external service integrations and shared resources:
- **Amazon Lex V2 Bots**: Creates and configures Lex bots based on `lex_specs.py` configuration:
  - **CCU Main Menu Bot** (`CcuMainMenu`): English alias (`ccu-mainmenu-en`), bot ID `00XJ0SQDIM`, attribute key `MainMenuBotEnglish`
  - **CCU Main Menu Spanish Bot** (`CcuMainMenuEs`): Spanish locale (`es_US`), alias (`ccu-mainmenu-es`), attribute key `MainMenuBotSpanish`
  - **CCU FAQ Bot** (`CcuFaq`): English and Spanish aliases, bot ID `47RGPFICWG`, attribute keys `FAQBotEnglish`, `FAQBotSpanish`
  - **CCU Reference Number Bot** (`CcuReferenceNumber`): English and Spanish aliases, bot ID `EQE9XDVGCZ`, attribute keys `GetReferenceBotEnglish`, `GetReferenceBotSpanish`
  - **OFT Menu Bot** (`OftMenu`): English alias (`oft-menu-en`), bot ID `GMDZOTMTJI`, attribute keys `MenuSelectionLexBot`, `OFT_LexBot`
  - **OFT Get Letter ID Bot** (`GetLetterId`): English alias (`oft-get-letter-id`), bot ID `LGMWUQBUQ3`, attribute key `GetLetterID_LexBot`
  - **Language Selection Bot** (`LanguageSelection`): English alias (`language-selection`), bot ID `J0UZRSYJYF`, attribute key `LanguageCheckBotARN`
  - **Service Desk Main Menu Bot** (`SdMainMenu`): English alias (`sd-mainmenu-en`), bot ID `FVQ3ZTNMMO`, attribute key `MainMenuBot`
  - **Service Desk Other Help Bot** (`SdOtherHelp`): English alias (`sd-other-help`), bot ID `SOVM3TGXHB`
  - **Service Desk Ticket Details Bot** (`SdTicketDetails`): English alias (`sd-ticket-details`), bot ID `WDO1IM5KLI`
  - **QiC Service Desk Bot** (`QicServiceDesk`): English alias (`qic-service-desk`), bot ID `WONQ6G3M35`
  - **QiC DIFS Bot** (`QicDifs`): English alias (`qic-difs`), bot ID `TENC0GAVYV`, attribute key `DIFS_LexBot`
  - **Callback Bot** (`CallbackBot`): Global callback bot, English alias (`callback`), bot ID `T2IBMPC1MG`, attribute key `CallbackLexBot`
  - **SMS Bot** (`SmsBot`): Future use, English alias (`sms-bot`), bot ID `PJ9IGDOXOY`
  - Bot discovery: Automatically discovers Lex bot exports from `lex_bots/` directory by scanning for `Bot.json` files
  - Locale discovery: Reads `BotLocales/{locale}/BotLocale.json` to determine supported locales
  - Fallback locales: Creates fallback intents (`AMAZON.FallbackIntent`, `DefaultMenuIntent`) if locale files missing
  - Service-linked role: Ensures Lex V2 service-linked role exists (deletion policy: RETAIN)
  - Alias ARNs published to SSM with legacy ARN mappings for flow compatibility
  - Attribute key mappings: Each alias can map to multiple attribute keys for flexible flow injection
- **Amazon Q in Connect (Wisdom)**: 
  - Creates Wisdom assistant (minimal if `ENABLE_WISDOM_DATA_INTEGRATION=false`)
  - Knowledge base with S3 integration (when `enable_wisdom_data_integration=true`)
  - Data source URI configurable via `WISDOM_DATA_SOURCE_URI` environment variable
  - Assistant ARN published to SSM
- **Connect Prompts**: 
  - Deploys audio prompt files from `prompts/` directory to S3 artifacts bucket
  - Creates Connect prompt resource (`shortmusic`) for hold music
  - Prompt ARN published to SSM
- **Survey Flow**: Post-contact survey flow for customer feedback. Loads from `OCFO-Survey-Flow.json` if available, otherwise creates minimal default survey flow. Flow ARN published to SSM.
- All external resource ARNs are published to SSM for use by contact flows. Lex aliases support attribute key mappings (e.g., `MainMenuBotEnglish`, `FAQBotEnglish`) for dynamic flow injection.

#### DynamoDbStack
Provides data persistence layer:
- **FAQ Content Table**: DynamoDB table with customer-managed KMS encryption, point-in-time recovery enabled, and pay-per-request billing
- Table name and ARN published to SSM for Lambda function configuration

#### LambdaStack
Deploys serverless compute functions with VPC integration:
- **FAQ Content Retrieval** (`faq_content_retrieval`): Retrieves FAQ content from DynamoDB and S3. Used by CCU Main Flow before invoking Lex FAQ bot. Synchronous invocation pattern.
- **AD Integration API** (`ad_integration_api`): Integrates with Oomnitza/Active Directory for user authentication, account status checks, password resets, and account unlocking. Used by Service Desk Self-Service and User Authentication flows. Supports operations: `checkStatus`, `unlockAccount`, `resetPassword`, `lookupPhone`, `sendVerificationCode`, `verifyCode`. Sends SMS via SNS for password resets and verification codes.
- **VIP Check Lambda** (`vip-check-lambda`): Validates VIP status for call routing by checking caller phone number against DynamoDB. Used by Service Desk Main Flow for routing decisions. Synchronous invocation pattern.
- **Zendesk Ticket Status Check** (`zendesk-ticket-status-check-lambda`): Queries Zendesk API for ticket status. Used by Service Desk Status Check Flow for self-service ticket inquiries. Synchronous invocation with ticket ID parameter.
- **Connect QIC Dynamic Agent** (`connect-qic-dynamic-agent`): Classifies customer intent for routing (Query Intent Classification). Used by Service Desk Main Flow, DIFS Flow, and CCU Main Flow for dynamic intent classification. Synchronous invocation pattern.
- **OCFO Prompts Lambda** (`ocfo-prompts-lambda`): Retrieves dynamic greeting prompts based on ALIAS and ContactFlowName attributes. Used by GreetingModule to provide context-aware greetings. Returns `promptGreetingEnglish` and `promptGreetingSpanish` attributes.
- **Service Linked Role Manager** (`service_linked_role_manager`): Custom resource Lambda for managing AWS service-linked roles (used by PipelineStack for CodeBuild and Lex V2 SLRs).
- All functions include:
  - Environment variable encryption using KMS (when enabled)
  - CloudWatch Logs with 1-year retention policies
  - IAM roles with least-privilege permissions
  - VPC deployment support for private network access (optional, configurable via `VPC_ID` environment variable)
  - Connect invocation permissions scoped to the instance
  - Python 3.11 runtime
  - Configurable timeout values (15-30 seconds depending on function)

#### ContactFlowsStack
Orchestrates contact flow deployment with dynamic parameter injection using a sophisticated flow processing pipeline:
- **CCU Main Flow** (`OCFO-CCU-MainFlow`): Main contact flow for Central Collection Unit. Uses OCIO hours (per requirement). Type: `CONTACT_FLOW`.
- **OFT Unclaimed Property Flow** (`OCFO-OFT-Unclaimed-Property-Flow`): Flow for unclaimed property inquiries. Uses OFT hours. Type: `CONTACT_FLOW`.
- **CCU Customer Queue Flow** (`OCFO-CCU-Customer-Queue`): Customer queue handling for CCU. Type: `CUSTOMER_QUEUE`. Published to SSM.
- **OFT Customer Queue Flow** (`OCFO-OFT-Unclaimed-Property-Customer-Queue`): Customer queue handling for OFT. Type: `CUSTOMER_QUEUE`. Published to SSM.
- **Service Desk Main Flow** (`OCFO-OCIO-Service-Desk-Flow`): Service Desk main contact flow. Uses OCIO hours. Type: `CONTACT_FLOW`.
- **Service Desk Status Check Flow** (`OCFO-OCIO-SD-SelfService-StatusCheck`): Self-service status check flow for ticket inquiries. Type: `CONTACT_FLOW`. Published to SSM.
- **Service Desk Customer Queue Flow** (`OCFO-Service-Desk-Customer-Queue`): Customer queue handling for Service Desk. Uses OCIO callback hours. Type: `CUSTOMER_QUEUE`. Published to SSM.
- **Extra Flows**: Automatically discovers and deploys additional flows from `connect_flows/` directory (excluding explicitly handled flows). Flow type inferred from filename (`CUSTOMER_QUEUE` if contains "customer-queue" or "inqueue", otherwise `CONTACT_FLOW`). Hours key inferred from flow name (OFT → `oft`, SD/SERVICE → `sd_callback`, DIFS/CCU → `ccu`).
- **Flow Processing Pipeline** (`infra/flows/`):
  - **ARN Replacement** (`arn_replacer.py`): Replaces hard-coded ARNs with SSM dynamic references (`{{resolve:ssm:...}}`) using comprehensive ARN mapping
  - **Attribute Rewriting** (`attribute_rewriter.py`): Injects customer queue parameters, service desk queue parameters, and Lex attribute parameters into contact attributes
  - **Action Normalization** (`action_normalizer.py`): Normalizes action identifiers, ensures proper error transitions, handles input timeout errors
  - **Hours Rewriting** (`hours_rewriter.py`): Injects hours of operation IDs from SSM parameters
  - **Module Rewriting** (`module_rewriter.py`): Replaces module ARNs with SSM dynamic references
  - **Prompt Rewriting** (`prompt_rewriter.py`): Injects prompt ARNs from SSM parameters
  - **Metadata Cleaning** (`metadata_cleaner.py`): Strips editor metadata not accepted by Connect API
  - **Token Registry** (`tokens.py`): Tracks legacy identifiers for backward compatibility
- **Flow Context** (`config.py`): Maintains shared state including ARN mappings, queue parameters, module parameters, Lex attribute parameters, and token registry
- **Service Desk Flow Transformations**: Special handling for Service Desk flows:
  - VIP check Lambda injection in main flow
  - Zendesk Lambda injection in status check flow
  - Queue redirects based on action identifiers
  - Event hooks configuration for customer queue flows
  - Callback Lex bot attribute injection
- **Lambda Function Discovery**: Automatically discovers Lambda function names referenced in flows and creates placeholder functions if not already provisioned

#### PipelineStack
Implements CI/CD automation with comprehensive rollback capabilities:
- **CodePipeline**: Automated deployment pipeline with GitHub integration via CodeStar Connections
  - Source: CodeStar Connections (GitHub repository)
  - Branch: Configurable via `REPOSITORY_BRANCH` environment variable
- **Synthesis Stage** (`Synth`):
  - Builds Python virtual environment
  - Installs CDK dependencies (`requirements.txt` and `infra/requirements.txt`)
  - Installs CDK CLI globally (`aws-cdk@2`)
  - Synthesizes CloudFormation templates with context parameters
  - Propagates environment variables (KMS ARNs, VPC config, etc.) to synth environment
  - Grants EC2 and SSM permissions for VPC/subnet lookups and parameter resolution
- **Deploy Stage** (`DeployStage`):
  - Instantiates all application stacks in dependency order:
    1. CoreStack
    2. HoursStack (depends on CoreStack)
    3. QueuesStack (depends on CoreStack, HoursStack)
    4. InQueueFlowStack (depends on CoreStack)
    5. ExternalRefsStack (depends on CoreStack)
    6. DynamoDbStack (depends on CoreStack)
    7. LambdaStack (depends on CoreStack, DynamoDbStack)
    8. ModulesStack (depends on CoreStack, LambdaStack, QueuesStack)
    9. ContactFlowsStack (depends on HoursStack, QueuesStack, ModulesStack, InQueueFlowStack, LambdaStack, ExternalRefsStack)
  - Handles flow/module discovery and Lambda function name discovery
  - Loads flow templates from `connect_flows/` directory
  - Configures stack dependencies automatically
- **Rollback Automation**:
  - EventBridge rule monitors CodePipeline execution state changes
  - Triggers Lambda function on pipeline failure
  - Rollback Lambda deletes stacks in reverse dependency order:
    1. Contact Flows (most dependent)
    2. Lambda
    3. DynamoDB
    4. External Refs
    5. InQueue
    6. Modules
    7. Queues
    8. Hours
    9. Core
  - Cleans up orphaned resources (S3 buckets, CloudWatch Log Groups)
  - Filters by project/environment pattern to avoid affecting other pipelines
- **Service-Linked Roles**: 
  - Ensures CodeBuild service-linked role exists (creates if missing, tolerates AccessDenied if already exists)
  - Lex V2 service-linked role managed by ExternalRefsStack
- **Pipeline Artifacts Bucket**: 
  - Publishes bucket name to SSM for cleanup scripts
  - Configures deletion policy (requires manual emptying before deletion)

### Deployment Architecture

The solution uses a two-stage deployment model:

1. **Pipeline Stack Deployment**: Manually deploy the pipeline stack, which creates the CI/CD infrastructure
2. **Application Stack Deployment**: The pipeline automatically deploys all application stacks whenever code is pushed to the configured branch

This approach separates infrastructure (pipeline) from application code, allowing independent updates while maintaining a fully automated deployment process.

### Prerequisites
- **Python 3.11+**: Required for CDK application and Lambda functions
- **Node.js 18+**: Required for CDK v2 CLI
- **AWS CLI**: Configured with appropriate credentials for target account/region
- **CDK v2**: Installed globally (`npm i -g aws-cdk@2`)
- **Docker** (optional): Required for Lambda bundling unless `SKIP_DOCKER_BUNDLING=1` is set
- **Access to cross-account KMS keys**: Required when `USE_KMS=true` (default) for cross-account key management
- **CodeStar Connection**: GitHub connection ARN for CodePipeline source integration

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

**Required for deployment** (when `USE_KMS=true`, which is the default):
```powershell
$env:S3_KMS_KEY_ARN = 'arn:aws:kms:region:account:key/key-id'      # KMS key for S3 bucket encryption
$env:DEFAULT_KMS_KEY_ARN = 'arn:aws:kms:region:account:key/key-id'  # KMS key for other services
```

**Note**: KMS keys are only required when `USE_KMS=true` (default). If `USE_KMS=false`, resources use AWS-managed encryption instead.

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
$env:RETAIN_CONNECT_INSTANCE = 'false'        # Retain Connect instance/SLR on stack deletion (default 'false')
```

**CDK context** (set automatically by scripts, or manually for direct CDK commands):
```powershell
$env:CDK_DEFAULT_ACCOUNT = 'YOUR_ACCOUNT_ID'
$env:CDK_DEFAULT_REGION  = 'us-east-1'
```

**Wisdom Integration** (optional):
```powershell
$env:ENABLE_WISDOM_DATA_INTEGRATION = 'true'  # Enable Wisdom knowledge base integration
$env:WISDOM_DATA_SOURCE_URI = 's3://bucket/path'  # S3 URI for knowledge base data source
```

**KMS Configuration** (optional):
```powershell
$env:USE_KMS = 'true'  # Enable customer-managed KMS encryption (default: true)
```

**Docker Bundling** (optional):
```powershell
$env:SKIP_DOCKER_BUNDLING = '0'  # Use Docker for Lambda bundling (default: 0/false)
```

### CDK Context Parameters

The app (`infra/app.py`) uses CDK context for configuration with the following precedence:

**Required Parameters** (must be set via environment variable or context):
- `PROJECT` or `-c project=dc-ocfo` - Project identifier used for resource naming
- `ENVIRONMENT` or `-c environment=dev` - Environment name (dev, staging, prod, etc.)
- `AWS_ACCOUNT_ID` or `CDK_DEFAULT_ACCOUNT` - AWS account ID for deployment
- `AWS_REGION` or `CDK_DEFAULT_REGION` - AWS region for deployment
- `CODESTAR_CONNECTION_ARN` - CodeStar Connections ARN for GitHub integration
- `REPOSITORY_FULL_NAME` - GitHub repository full name (e.g., `org/repo`)
- `REPOSITORY_BRANCH` - GitHub branch name for pipeline to monitor

**Optional Parameters** (with defaults):
- `USE_KMS` or `-c use_kms=true|false` - Enable customer-managed KMS encryption (default: `true`)
- `RETAIN_CONNECT_INSTANCE` or `-c retain_connect_instance=true|false` - Retain Connect instance/SLR on stack deletion (default: `false`)
- `ENABLE_WISDOM_DATA_INTEGRATION` or `-c enable_wisdom_data_integration=true|false` - Enable Wisdom knowledge base integration (default: `false`)
- `WISDOM_DATA_SOURCE_URI` or `-c wisdom_data_source_uri=...` - S3 URI for Wisdom knowledge base data source (default: empty)

**Conditional Requirements**:
- `S3_KMS_KEY_ARN` and `DEFAULT_KMS_KEY_ARN` - Required only when `USE_KMS=true` (default)

**Context Parameter Precedence**:
1. Environment variables (highest priority)
2. CDK context parameters (`-c key=value`)
3. Default values (if applicable)

**Validation**:
- `app.py` validates that required environment variables are set and raises `ValueError` if missing
- KMS key ARNs are validated to ensure they start with `arn:` when `USE_KMS=true`

### SSM Parameter Organization

All resources publish their identifiers to SSM Parameter Store under `/connect/{project}/{environment}/...`:

**Instance Parameters**:
- `instance/id` - Connect instance ID
- `instance/arn` - Connect instance ARN

**Hours Parameters**:
- `hours/ccu`, `hours/ccu/id` - CCU hours ARN and ID
- `hours/ccu/callback`, `hours/ccu/callback/id` - CCU callback hours ARN and ID
- `hours/oft`, `hours/oft/id` - OFT hours ARN and ID
- `hours/oft/callback`, `hours/oft/callback/id` - OFT callback hours ARN and ID
- `hours/ocio`, `hours/ocio/id` - OCIO hours ARN and ID
- `hours/ocio/callback`, `hours/ocio/callback/id` - OCIO callback hours ARN and ID

**Queue Parameters**:
- `queue/search` - Search Queue ARN
- `queue/claims-property` - Claims Property Queue ARN
- `queue/holder-report` - Holder Report Queue ARN
- `queue/audit-letter` - Audit Letter Queue ARN
- `queue/other-letters` - Other Letters Queue ARN
- `queue/car-boot` - Car Boot Queue ARN
- `queue/dmv` - DMV Queue ARN
- `queue/harris` - Harris Queue ARN
- `queue/other` - Other Queue ARN
- `queue/sd/application-request` - Service Desk Application Request Queue ARN
- `queue/sd/equipment-request` - Service Desk Equipment Request Queue ARN
- `queue/sd/other-requests` - Service Desk Other Requests Queue ARN
- `queue/sd/vip` - Service Desk VIP Queue ARN
- `queue/sd/vpn` - Service Desk VPN Query Queue ARN
- `queue/sd/status-check` - Service Desk Status Check Queue ARN
- `queue/sd/default` - Service Desk Default Queue ARN
- `queue/basic` - Basic Queue ARN (User Authentication)
- `queue/oft-callback` - OFT Callback Queue ARN
- `queue/difs/general` - DIFS General Queue ARN
- `queue/difs/callback` - DIFS Callback Queue ARN

**Module Parameters**:
- `module/broadcast`, `module/broadcast/id` - Broadcast module ARN and ID
- `module/emergency`, `module/emergency/id` - Emergency module ARN and ID
- `module/{name}`, `module/{name}/id` - Additional discovered modules (e.g., `module/sms`, `module/sms/id`)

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
- `lambda/ocfo-prompts/arn` - OCFO prompts Lambda ARN
- `lambda/qic-dynamic-agent/arn` - QIC dynamic agent Lambda ARN

**External Service Parameters**:
- `lex/ccu/mainmenu/aliasOrBot` - CCU main menu Lex bot alias ARN (English)
- `lex/ccu/mainmenu/es/alias` - CCU main menu Lex bot alias ARN (Spanish)
- `lex/ccu/faq/alias` - CCU FAQ Lex bot alias ARN (English)
- `lex/ccu/faq/es/alias` - CCU FAQ Lex bot alias ARN (Spanish)
- `lex/ccu/reference-number/en/alias` - CCU Reference Number Lex bot alias ARN (English)
- `lex/ccu/reference-number/es/alias` - CCU Reference Number Lex bot alias ARN (Spanish)
- `lex/oft/menu/alias` - OFT menu Lex bot alias ARN
- `lex/oft/getletterid/alias` - OFT Get Letter ID Lex bot alias ARN
- `lex/sd/mainmenu/alias` - Service Desk main menu Lex bot alias ARN
- `lex/sd/other-help/alias` - Service Desk other help Lex bot alias ARN
- `lex/sd/ticket-details/alias` - Service Desk ticket details Lex bot alias ARN
- `lex/sd/qic/alias` - Service Desk QiC classification Lex bot alias ARN
- `lex/difs/qic/alias` - DIFS QiC classification Lex bot alias ARN
- `lex/callback/alias` - Global callback Lex bot alias ARN
- `lex/language-selection/alias` - Language selection Lex bot alias ARN
- `lex/sms/alias` - SMS Lex bot alias ARN (future use)
- `wisdom/assistant/arn` - Amazon Q Wisdom assistant ARN
- `prompt/shortmusic/arn` - Short music prompt ARN
- `flow/survey` - Survey flow ARN

**DynamoDB Parameters**:
- `ddb/faq-content/name` - DynamoDB table name
- `ddb/faq-content/arn` - DynamoDB table ARN

**IAM Parameters**:
- `iam/kms-cross-account/role-arn` - Cross-account KMS access role ARN

**Pipeline Parameters**:
- `pipeline/artifacts-bucket` - CodePipeline artifacts bucket name (for cleanup scripts)

**Artifacts Parameters**:
- `artifacts/bucket` - S3 artifacts bucket name

These parameters enable contact flows to resolve resource references dynamically at runtime, eliminating hard-coded ARNs and supporting multi-environment deployments. Parameters are organized hierarchically under `/connect/{project}/{environment}/` for easy discovery and management.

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

### Flow Processing Architecture

The contact flow processing pipeline (`infra/flows/pipeline.py`) transforms static JSON templates into dynamic, environment-aware flows using a composable transformation pipeline:

**Processing Order**:
1. **Pre-Transforms**: Custom transformations applied before standard processing (configured via `FlowBuildConfig.pre_transforms`)
2. **ARN Replacement** (`arn_replacer.py`): 
   - Replaces hard-coded ARNs with SSM dynamic references using normalized ARN mapping
   - Uses token registry for legacy identifier placeholders
   - Normalizes lookup keys (case-insensitive, GUID normalization, path extraction)
   - Skips already-resolved SSM references
3. **Attribute Rewriting** (`attribute_rewriter.py`):
   - Rewrites `Parameters.Attributes` blocks with environment-specific references
   - Injects customer queue parameters (`OCFOCustomerQueue`, `OCFOSDCustomerQueue`)
   - Replaces queue ARNs in attribute values
   - Injects Lex bot alias ARNs into attribute keys
   - Replaces `FlowModuleId` references with SSM dynamic references
4. **Prompt Rewriting** (`prompt_rewriter.py`): Injects prompt ARNs from SSM parameters
5. **Hours Rewriting** (`hours_rewriter.py`): Injects hours of operation IDs from SSM parameters
6. **Action Normalization** (`action_normalizer.py`) - if enabled:
   - Sanitizes action identifiers (removes special characters, ensures uniqueness)
   - Normalizes Wisdom assistant ARNs (replaces with SSM ref or converts to MessageParticipant if not configured)
   - Rewrites transitions to use sanitized identifiers
   - Updates metadata (`ActionMetadata`) to reference sanitized identifiers
   - Preserves action relationships (children, fragments)
7. **Metadata Cleaning** (`metadata_cleaner.py`): Strips editor-specific metadata not accepted by Connect API
8. **Post-Transforms**: Custom transformations applied after standard processing (e.g., Service Desk flow-specific logic)
9. **Token Registry Stringification** (`tokens.py`): Replaces token placeholders with actual values

**Key Features**:
- **Normalized Lookup Keys**: Generates variations (case-insensitive, trimmed, GUID normalized) for reliable ARN matching
- **Token Registry**: Tracks legacy identifiers for backward compatibility and placeholder substitution
- **Queue Aliases**: Supports multiple names for the same queue (e.g., `ServiceDeskDefaultQueue` → `Service Desk Default Queue`)
- **Flow Context**: Maintains shared state (ARN mappings, queue params, module params, Lex params) across flow builds
- **Deep Copy**: Templates are deep-copied before processing to avoid mutating originals

### Lambda Function Discovery

The `DeployStage` automatically discovers Lambda function names referenced in contact flows:
- Scans `connect_flows/` directory for Lambda function ARNs
- Normalizes function names by stripping project-environment prefix
- Creates placeholder functions for discovered names not already provisioned
- Uses `_samples/hello` template for placeholder functions

### Lex Bot Discovery

The `ExternalRefsStack` automatically discovers Lex bot exports:
- Scans `lex_bots/` directory for bot export folders
- Reads `Bot.json` and `BotLocales/{locale}/BotLocale.json` files
- Creates bots with discovered locales or fallback locales
- Configures aliases based on `lex_specs.py` specifications

### Notes

- Contact flow JSONs in `connect_flows/` are processed at deployment time to inject SSM dynamic references. Update these files and redeploy to modify IVR logic.
- Lambda functions are bundled from source during deployment using CDK's Python bundling feature (Docker-based by default, can be skipped with `SKIP_DOCKER_BUNDLING=1`).
- The pipeline automatically handles stack dependencies and deployment order via `DeployStage`.
- Cross-account KMS key usage requires proper key policies and IAM role configurations in both accounts. See `scripts/kms_policy/` for templates.
- The `UserAuthentication-Flow.json` exists in `connect_flows/` but is not currently deployed by the CDK stack. It may be deployed manually or integrated in future updates.
- VPC configuration for Lambda functions is optional. If `VPC_ID` is not provided, Lambda functions deploy without VPC attachment.
- Service-linked roles (Connect, Lex V2, CodeBuild) are retained on stack deletion for reuse. Use cleanup scripts to remove if needed.
- Routing profiles must be manually deleted before queues to prevent deletion hangs (deletion policy: RETAIN).
- Connect instances cannot be deleted if they have active flows, queues, or other resources attached. Set `RETAIN_CONNECT_INSTANCE=true` to prevent accidental deletion.
- Pipeline artifacts bucket requires manual emptying before deletion (even with DESTROY removal policy).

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



